"""Importing a character sheet from an outside source (D&D Beyond first).

The player reads their sheet (by link, or by pasting its JSON), sees what Marches understood, and the
form is filled in for them. Nothing is attached to a character until they submit it, and the DM
sees a report with the import: level and gold against the campaign's starting values, homebrew,
magic items, and whether the same sheet is already in the campaign.
"""

import logging
import uuid
from datetime import timedelta
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, Membership, get_membership
from app.integrations.sheets import SheetImportError, SheetSnapshot, available_providers, get_provider, limits
from app.modules.characters.models import Character, CharacterSheetImport, CharacterStatus, SheetImportStatus
from app.modules.media.router import save_image_bytes
from app.rulesets import get_ruleset

router = APIRouter(tags=["characters"])
log = logging.getLogger(__name__)

IMPORT_TTL = timedelta(days=1)
MAX_PASTE_KEYS = 400
PORTRAIT_MAX = 5 * 1024 * 1024
# A sheet already used by a character in one of these states can't be imported again.
BLOCKING = (CharacterStatus.pending.value, CharacterStatus.active.value, CharacterStatus.missing.value)


class SheetImportIn(BaseModel):
    provider: str = Field(default="dndbeyond", max_length=30)
    url: str | None = Field(default=None, max_length=500)
    data: dict[str, Any] | None = None  # the sheet's JSON, pasted by the player

    @model_validator(mode="after")
    def _one(self) -> "SheetImportIn":
        if (self.url is None) == (self.data is None):
            raise ValueError("Give either a link or the sheet's JSON")
        if self.data is not None and len(self.data) > MAX_PASTE_KEYS:
            raise ValueError("That JSON is too large to be a character")
        return self


class SheetImportOut(BaseModel):
    id: uuid.UUID
    provider: str
    method: str
    external_id: str
    snapshot: SheetSnapshot
    report: dict[str, Any]
    prefill: dict[str, str]
    portrait_id: uuid.UUID | None


class ProviderOut(BaseModel):
    key: str
    name: str
    link_import: bool


@router.get("/sheet-providers", response_model=list[ProviderOut])
def list_providers(user: CurrentUser) -> list[ProviderOut]:
    s = get_settings()
    return [ProviderOut(key=p.key, name=p.name, link_import=p.key != "dndbeyond" or s.ddb_import_enabled)
            for p in available_providers()]


def build_report(db: Session, m: Membership, snap: SheetSnapshot, method: str,
                 exclude_character: uuid.UUID | None = None) -> dict[str, Any]:
    camp = m.campaign
    ruleset = get_ruleset(camp.ruleset_key)
    start_level = ruleset.level_for_xp(camp.default_starting_xp)
    dupes = []
    if snap.external_id:
        stmt = select(Character).where(
            Character.campaign_id == camp.id, Character.sheet_provider == snap.provider,
            Character.sheet_external_id == snap.external_id, Character.status.in_(BLOCKING),
        )
        if exclude_character:
            stmt = stmt.where(Character.id != exclude_character)
        dupes = [{"id": str(c.id), "name": c.name, "status": c.status} for c in db.scalars(stmt)]
    gold = snap.gold_value()
    return {
        "method": method,
        # Pasted JSON can be edited before it's pasted; a link was read from the provider directly.
        "player_supplied": method != "link",
        "level": snap.level,
        "campaign_start_level": start_level,
        "level_above_start": snap.level > start_level,
        "xp": snap.xp,
        "gold": gold,
        "campaign_start_gold": camp.default_starting_gold,
        "gold_above_start": gold > camp.default_starting_gold,
        "homebrew": [h.model_dump() for h in snap.homebrew],
        "magic_items": len(snap.magic_items),
        "duplicates": dupes,
        "warnings": list(snap.warnings),
    }


def _copy_portrait(db: Session, provider, url: str, campaign_id: uuid.UUID, user_id: uuid.UUID) -> uuid.UUID | None:
    if not url or not provider.portrait_allowed(url):
        return None
    try:
        with httpx.Client(timeout=httpx.Timeout(10.0, connect=5.0), follow_redirects=False) as client, \
                client.stream("GET", url) as r:
            if r.status_code != 200:
                return None
            body = bytearray()
            for chunk in r.iter_bytes():
                body.extend(chunk)
                if len(body) > PORTRAIT_MAX:
                    return None
        return save_image_bytes(db, campaign_id, user_id, bytes(body), "portrait").id
    except (httpx.HTTPError, HTTPException) as exc:
        log.info("portrait copy skipped: %s", exc)
        return None


@router.post("/campaigns/{campaign_id}/sheet-imports", response_model=SheetImportOut, status_code=201)
def import_sheet(campaign_id: uuid.UUID, body: SheetImportIn, user: CurrentUser, db: DB) -> SheetImportOut:
    m = get_membership(db, campaign_id, user)
    method = "link" if body.url is not None else "paste"
    try:
        provider = get_provider(body.provider)
        limits.check_user(user.id)
        if body.url is not None:
            ext_id = provider.parse_ref(body.url)
            raw = limits.cached(provider.key, ext_id)
            if raw is None:
                limits.before_fetch(provider.key)
                raw = provider.fetch(ext_id)
                limits.store(provider.key, ext_id, raw)
        else:
            raw = provider.unwrap(body.data)
            ext_id = ""
        parsed = provider.parse(raw, utcnow())
    except SheetImportError as e:
        db.add(CharacterSheetImport(
            campaign_id=campaign_id, user_id=user.id, provider=body.provider[:30], method=method,
            status=SheetImportStatus.failed.value, error=f"{e.code}: {e.message}"[:2000],
        ))
        db.commit()
        raise HTTPException(e.status, e.message) from None

    snap = parsed.snapshot
    if ext_id and snap.external_id != ext_id:
        # The response is for a different character than the link: trust the link's id.
        snap.external_id = ext_id
        snap.url = provider.canonical_url(ext_id)
    if not snap.name:
        raise HTTPException(422, "That sheet has no character name")

    portrait_id = _copy_portrait(db, provider, parsed.avatar_url, campaign_id, user.id) if parsed.avatar_url else None
    report = build_report(db, m, snap, method)
    imp = CharacterSheetImport(
        campaign_id=campaign_id, user_id=user.id, provider=provider.key, method=method,
        external_id=snap.external_id, status=SheetImportStatus.preview.value,
        snapshot=snap.model_dump(mode="json"), report=report,
    )
    db.add(imp)
    db.flush()
    audit(db, "character.sheet_read", actor_id=user.id, campaign_id=campaign_id, target_type="sheet_import",
          target_id=imp.id, provider=provider.key, method=method, external_id=snap.external_id)
    db.commit()
    return SheetImportOut(
        id=imp.id, provider=imp.provider, method=method, external_id=snap.external_id, snapshot=snap, report=report,
        prefill={
            "name": snap.name, "ancestry": snap.ancestry, "char_class": snap.class_summary[:120],
            "background": snap.background, "sheet_url": snap.url, "biography": parsed.backstory,
        },
        portrait_id=portrait_id,
    )


def apply_import(db: Session, m: Membership, c: Character, import_id: uuid.UUID) -> None:
    """Attach a previewed import to a character being created. Raises HTTPException if it can't be used."""
    imp = db.get(CharacterSheetImport, import_id)
    if (
        imp is None or imp.campaign_id != c.campaign_id or imp.user_id != m.user.id
        or imp.status != SheetImportStatus.preview.value or imp.created_at < utcnow() - IMPORT_TTL
    ):
        raise HTTPException(400, "That sheet import has expired or was already used. Import the sheet again.")
    snap = SheetSnapshot.model_validate(imp.snapshot)
    report = build_report(db, m, snap, imp.method)
    if report["duplicates"]:
        d = report["duplicates"][0]
        raise HTTPException(409, f"This sheet is already in the campaign as {d['name']}.")
    c.sheet_provider = imp.provider
    c.sheet_external_id = snap.external_id or None
    c.sheet_synced_at = snap.fetched_at
    c.system_data = {**(c.system_data or {}), "sheet": imp.snapshot, "sheet_report": report}
    if not c.sheet_url and snap.url:
        c.sheet_url = snap.url
    imp.character_id = c.id
    imp.status = SheetImportStatus.applied.value
    imp.report = report
    audit(db, "character.sheet_import", actor_id=m.user.id, campaign_id=c.campaign_id, target_type="character",
          target_id=c.id, provider=imp.provider, method=imp.method, external_id=snap.external_id,
          level=snap.level, homebrew=len(snap.homebrew))
