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
from app.integrations.sheets import (
    ParsedSheet,
    SheetImportError,
    SheetSnapshot,
    available_providers,
    get_provider,
    limits,
)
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
    except Exception as exc:  # noqa: BLE001  a portrait that won't copy shouldn't sink the import
        log.info("portrait copy skipped: %r", exc)
        db.rollback()
        return None


def read_sheet(
    db: Session, campaign_id: uuid.UUID, user_id: uuid.UUID, provider_key: str, url: str | None,
    data: dict[str, Any] | None, character_id: uuid.UUID | None = None,
) -> tuple[Any, ParsedSheet, str]:
    """Read and parse a sheet by link (or a bare id) or from pasted JSON. Returns (provider, parsed,
    method). A failure is recorded, committed, and raised as an HTTPException."""
    method = "link" if url is not None else "paste"
    try:
        provider = get_provider(provider_key)
        limits.check_user(user_id)
        if url is not None:
            ext_id = provider.parse_ref(url)
            raw = limits.cached(provider.key, ext_id)
            if raw is None:
                limits.before_fetch(provider.key)
                raw = provider.fetch(ext_id)
                limits.store(provider.key, ext_id, raw)
        else:
            raw = provider.unwrap(data)
            ext_id = ""
        parsed = provider.parse(raw, utcnow())
    except SheetImportError as e:
        db.add(CharacterSheetImport(
            campaign_id=campaign_id, character_id=character_id, user_id=user_id, provider=provider_key[:30],
            method=method, status=SheetImportStatus.failed.value, error=f"{e.code}: {e.message}"[:2000],
        ))
        db.commit()
        raise HTTPException(e.status, e.message) from None
    except Exception:
        # Anything unexpected (a sheet shape the parser has never seen): keep the reason in the log and
        # the import history, and give the player something to do instead of a bare server error.
        log.exception("sheet import from %s failed", provider_key)
        db.rollback()
        db.add(CharacterSheetImport(
            campaign_id=campaign_id, character_id=character_id, user_id=user_id, provider=provider_key[:30],
            method=method, status=SheetImportStatus.failed.value, error="internal: unexpected error reading the sheet",
        ))
        db.commit()
        raise HTTPException(
            502, "Marches couldn't read that sheet. The server log has the details; pasting the sheet's JSON may work.",
        ) from None
    snap = parsed.snapshot
    if ext_id and snap.external_id != ext_id:
        # The response is for a different character than the link: trust the link's id.
        snap.external_id = ext_id
        snap.url = provider.canonical_url(ext_id)
    if not snap.name:
        raise HTTPException(422, "That sheet has no character name")
    return provider, parsed, method


@router.post("/campaigns/{campaign_id}/sheet-imports", response_model=SheetImportOut, status_code=201)
def import_sheet(campaign_id: uuid.UUID, body: SheetImportIn, user: CurrentUser, db: DB) -> SheetImportOut:
    m = get_membership(db, campaign_id, user)
    provider, parsed, method = read_sheet(db, campaign_id, user.id, body.provider, body.url, body.data)
    snap = parsed.snapshot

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


# ---- refresh, diff and DM review ---------------------------------------------------------------

ABILITY_LABELS = {"str": "STR", "dex": "DEX", "con": "CON", "int": "INT", "wis": "WIS", "cha": "CHA"}


def _change(field: str, label: str, old: Any, new: Any, review: bool = False) -> dict[str, Any]:
    return {"field": field, "label": label, "old": old, "new": new, "review": review}


def diff_sheets(old: dict[str, Any], new: SheetSnapshot) -> list[dict[str, Any]]:
    """What changed between the stored snapshot and a fresh one. `review` marks changes a DM must
    accept: who the character is (name, ancestry), how far they've come (level, classes), new magic
    items and new feats. Everything else (HP, AC, ability scores, spells, gear, coin...) just updates."""
    o = SheetSnapshot.model_validate(old) if old else None
    n = new
    out: list[dict[str, Any]] = []
    if o is None:
        return [_change("sheet", "Sheet", None, "linked", review=False)]
    if o.name != n.name:
        out.append(_change("name", "Name", o.name, n.name, review=True))
    if o.ancestry != n.ancestry:
        out.append(_change("ancestry", "Ancestry", o.ancestry, n.ancestry, review=True))
    if o.level != n.level:
        out.append(_change("level", "Level", o.level, n.level, review=True))
    if o.class_summary != n.class_summary:
        out.append(_change("classes", "Classes", o.class_summary, n.class_summary, review=True))
    if o.background != n.background:
        out.append(_change("background", "Background", o.background, n.background))
    for k, label in ABILITY_LABELS.items():
        if o.abilities.get(k) != n.abilities.get(k):
            out.append(_change(f"abilities.{k}", label, o.abilities.get(k), n.abilities.get(k)))
    for f, label in (("hp_max", "Max HP"), ("ac", "AC"), ("speed", "Speed"), ("xp", "Sheet XP")):
        if getattr(o, f) != getattr(n, f):
            out.append(_change(f, label, getattr(o, f), getattr(n, f)))
    if o.gold_value() != n.gold_value():
        out.append(_change("coin", "Coin (gp)", o.gold_value(), n.gold_value()))
    old_items = {m.name for m in o.magic_items}
    new_items = {m.name for m in n.magic_items}
    if new_items - old_items:
        out.append(_change("magic_items.added", "New magic items", None, sorted(new_items - old_items), review=True))
    if old_items - new_items:
        out.append(_change("magic_items.removed", "Magic items gone", sorted(old_items - new_items), None))
    for f, label in (("spells", "spells"), ("feats", "feats")):
        before = {x.name if hasattr(x, "name") else x for x in getattr(o, f)}
        after = {x.name if hasattr(x, "name") else x for x in getattr(n, f)}
        if after - before:
            out.append(_change(f"{f}.added", f"New {label}", None, sorted(after - before), review=f == "feats"))
        if before - after:
            out.append(_change(f"{f}.removed", f"{label.capitalize()} gone", sorted(before - after), None))
    old_hb = {(h.kind, h.name) for h in o.homebrew}
    new_hb = [f"{name} ({kind})" for kind, name in sorted({(h.kind, h.name) for h in n.homebrew} - old_hb)]
    if new_hb:
        out.append(_change("homebrew.added", "New homebrew", None, new_hb, review=True))
    old_gear = {(g.name, g.quantity) for g in o.gear}
    new_gear = {(g.name, g.quantity) for g in n.gear}
    if old_gear != new_gear and o.gear:
        gained = sorted(f"{q} × {name}" for name, q in new_gear - old_gear)
        lost = sorted(f"{q} × {name}" for name, q in old_gear - new_gear)
        out.append(_change("gear", "Gear", lost or None, gained or None))
    skip = {"fetched_at", "warnings"}
    if not out and o.model_dump(exclude=skip) != n.model_dump(exclude=skip):
        # Something not listed above (a prepared spell, a skill, an equipped item...): still worth saving.
        out.append(_change("details", "Other sheet details", None, "updated"))
    return out


def _held_back(old: dict[str, Any], new: SheetSnapshot) -> dict[str, Any]:
    """The new snapshot with the parts that need review kept at their old values."""
    o = SheetSnapshot.model_validate(old)
    merged = new.model_copy(deep=True)
    merged.name, merged.ancestry, merged.level, merged.classes = o.name, o.ancestry, o.level, o.classes
    old_names = {m.name for m in o.magic_items}
    merged.magic_items = [m for m in new.magic_items if m.name in old_names]
    merged.gear = [g for g in new.gear if not g.magic or g.name in old_names]
    merged.feats = [f for f in new.feats if f in o.feats]
    old_hb = {(h.kind, h.name) for h in o.homebrew}
    merged.homebrew = [h for h in new.homebrew if (h.kind, h.name) in old_hb]
    return merged.model_dump(mode="json")


class RefreshIn(BaseModel):
    url: str | None = Field(default=None, max_length=500)  # only needed to link a sheet for the first time
    data: dict[str, Any] | None = None  # pasted JSON instead of reading by link

    @model_validator(mode="after")
    def _size(self) -> "RefreshIn":
        if self.url is not None and self.data is not None:
            raise ValueError("Give either a link or the sheet's JSON, not both")
        if self.data is not None and len(self.data) > MAX_PASTE_KEYS:
            raise ValueError("That JSON is too large to be a character")
        return self


class RefreshOut(BaseModel):
    result: str  # unchanged, applied, review
    applied: list[dict[str, Any]]
    pending: list[dict[str, Any]]
    import_id: uuid.UUID | None


class SheetReviewIn(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    note: str = Field(default="", max_length=2000)


class SheetImportHistory(BaseModel):
    id: uuid.UUID
    created_at: Any
    method: str
    status: str
    by: str | None
    changes: list[dict[str, Any]]
    error: str


def _char_for_sheet(db: Session, char_id: uuid.UUID, user) -> tuple[Character, Membership]:
    c = db.get(Character, char_id)
    if c is None:
        raise HTTPException(404, "Character not found")
    m = get_membership(db, c.campaign_id, user)
    if not (m.is_dm or c.owner_id == user.id):
        raise HTTPException(404 if c.status not in BLOCKING else 403, "Only the owner or a DM can do that")
    return c, m


def _notify_dms(db: Session, c: Character, text: str) -> None:
    from app.modules.campaigns.models import CampaignMember, Role
    from app.modules.notifications.service import notify

    dms = db.scalars(select(CampaignMember.user_id).where(
        CampaignMember.campaign_id == c.campaign_id, CampaignMember.role.in_((Role.dm.value, Role.admin.value)),
    ))
    for uid in dms:
        notify(db, uid, c.campaign_id, "character.sheet_review", text, f"/c/{c.campaign_id}/characters/{c.id}")


def _finish(db: Session, c: Character) -> None:
    from app.core.events import publish
    from app.modules.discord.outbox import enqueue
    from app.modules.notifications.service import flush_events

    enqueue(db, c.campaign_id, "character", c.id)
    db.commit()
    flush_events(db)
    publish(c.campaign_id, "characters.updated", character_id=c.id)


@router.post("/characters/{char_id}/sheet-refresh", response_model=RefreshOut)
def refresh_sheet(char_id: uuid.UUID, body: RefreshIn, user: CurrentUser, db: DB) -> RefreshOut:
    """Read the character's sheet again and update what Marches shows. Changes to level, classes,
    name, ancestry and new magic items or homebrew wait for a DM, unless a DM ran the refresh or the
    character hasn't been approved yet (the DM sees everything at approval then)."""
    c, m = _char_for_sheet(db, char_id, user)
    if c.status in (CharacterStatus.retired.value, CharacterStatus.deceased.value):
        raise HTTPException(409, "Retired and fallen characters keep their last sheet")
    provider_key = c.sheet_provider or "dndbeyond"
    url = body.url
    if body.data is None and url is None:
        if not c.sheet_external_id:
            raise HTTPException(422, "This character has no linked sheet yet. Give the sheet's link.")
        url = c.sheet_external_id
    try:
        other_sheet = url is not None and c.sheet_external_id and \
            get_provider(provider_key).parse_ref(url) != c.sheet_external_id
    except SheetImportError as e:
        raise HTTPException(e.status, e.message) from None
    if other_sheet:
        raise HTTPException(409, "That's a different character's sheet")
    provider, parsed, method = read_sheet(db, c.campaign_id, user.id, provider_key, url, body.data, c.id)
    snap = parsed.snapshot
    if method == "paste" and c.sheet_external_id and snap.external_id and snap.external_id != c.sheet_external_id:
        raise HTTPException(409, "That's a different character's sheet")
    if not c.sheet_external_id and snap.external_id:
        dupes = build_report(db, m, snap, method, exclude_character=c.id)["duplicates"]
        if dupes:
            raise HTTPException(409, f"This sheet is already in the campaign as {dupes[0]['name']}.")

    sd = dict(c.system_data or {})
    old = sd.get("sheet") or {}
    changes = diff_sheets(old, snap)
    pending = [x for x in changes if x["review"]]
    applied = [x for x in changes if not x["review"]]
    direct = m.is_dm or c.status in (CharacterStatus.pending.value, CharacterStatus.rejected.value) or not old
    if direct:
        applied, pending = changes, []

    # A newer refresh replaces any review still waiting.
    for prev in db.scalars(select(CharacterSheetImport).where(
        CharacterSheetImport.character_id == c.id, CharacterSheetImport.status == SheetImportStatus.review.value,
    )):
        prev.status = SheetImportStatus.superseded.value
    sd.pop("sheet_review", None)

    imp = CharacterSheetImport(
        campaign_id=c.campaign_id, character_id=c.id, user_id=user.id, provider=provider.key, method=method,
        external_id=snap.external_id or (c.sheet_external_id or ""),
        status=(SheetImportStatus.review if pending else SheetImportStatus.applied).value,
        snapshot=snap.model_dump(mode="json"), report={"changes": changes, "player_supplied": method != "link"},
    )
    db.add(imp)
    db.flush()
    if not changes:
        c.sheet_synced_at = snap.fetched_at
        db.commit()
        return RefreshOut(result="unchanged", applied=[], pending=[], import_id=imp.id)

    sd["sheet"] = snap.model_dump(mode="json") if direct else _held_back(old, snap)
    if c.status in (CharacterStatus.pending.value, CharacterStatus.rejected.value) or not old:
        sd["sheet_report"] = build_report(db, m, snap, method, exclude_character=c.id)
    if pending:
        sd["sheet_review"] = {"import_id": str(imp.id), "changes": pending, "requested_at": utcnow().isoformat(),
                              "by": m.user.display_name, "player_supplied": method != "link"}
        summary = ", ".join(f"{x['label']} {x['old'] if x['old'] is not None else ''}→{x['new']}" for x in pending
                            if x["field"] in ("level", "classes"))
        _notify_dms(db, c, f"{c.name}'s sheet changed and needs a look" + (f": {summary}" if summary else "."))
    c.system_data = sd
    c.sheet_provider = provider.key
    if snap.external_id and not c.sheet_external_id:
        c.sheet_external_id = snap.external_id
    if not c.sheet_url and snap.url:
        c.sheet_url = snap.url
    c.sheet_synced_at = snap.fetched_at
    audit(db, "character.sheet_refresh", actor_id=user.id, campaign_id=c.campaign_id, target_type="character",
          target_id=c.id, method=method, applied=[x["field"] for x in applied], pending=[x["field"] for x in pending])
    _finish(db, c)
    return RefreshOut(result="review" if pending else "applied", applied=applied, pending=pending, import_id=imp.id)


@router.post("/sheet-imports/{import_id}/review", response_model=RefreshOut)
def review_sheet_changes(import_id: uuid.UUID, body: SheetReviewIn, user: CurrentUser, db: DB) -> RefreshOut:
    from app.core.deps import require
    from app.modules.campaigns.models import Role
    from app.modules.notifications.service import notify

    imp = db.get(CharacterSheetImport, import_id)
    if imp is None or imp.character_id is None:
        raise HTTPException(404, "Not found")
    m = get_membership(db, imp.campaign_id, user)
    require(m, Role.dm)
    if imp.status != SheetImportStatus.review.value:
        raise HTTPException(409, "These changes were already dealt with or replaced by a newer refresh")
    c = db.get(Character, imp.character_id)
    db.refresh(c, with_for_update=True)
    sd = dict(c.system_data or {})
    pending = (sd.get("sheet_review") or {}).get("changes", [])
    sd.pop("sheet_review", None)
    if body.decision == "approve":
        snap = SheetSnapshot.model_validate(imp.snapshot)
        sd["sheet"] = imp.snapshot
        c.char_class = snap.class_summary[:120] or c.char_class
        c.ancestry = snap.ancestry[:80] or c.ancestry
        imp.status = SheetImportStatus.applied.value
        text = f"A DM accepted the sheet changes for {c.name}."
    else:
        imp.status = SheetImportStatus.rejected.value
        text = f"A DM turned down the sheet changes for {c.name}" + (f": {body.note}" if body.note else ".")
    imp.report = {**(imp.report or {}), "review_note": body.note, "reviewed_by": m.user.display_name}
    c.system_data = sd
    notify(db, c.owner_id, c.campaign_id, "character.sheet_review", text, f"/c/{c.campaign_id}/characters/{c.id}")
    audit(db, "character.sheet_review", actor_id=user.id, campaign_id=c.campaign_id, target_type="character",
          target_id=c.id, decision=body.decision, note=body.note, import_id=str(imp.id))
    _finish(db, c)
    approved = body.decision == "approve"
    return RefreshOut(result="applied" if approved else "rejected", applied=pending if approved else [],
                      pending=[], import_id=imp.id)


@router.get("/characters/{char_id}/sheet-imports", response_model=list[SheetImportHistory])
def sheet_history(char_id: uuid.UUID, user: CurrentUser, db: DB, limit: int = 20) -> list[SheetImportHistory]:
    from app.modules.users.models import User

    c, _ = _char_for_sheet(db, char_id, user)
    rows = list(db.scalars(
        select(CharacterSheetImport).where(CharacterSheetImport.character_id == c.id)
        .order_by(CharacterSheetImport.created_at.desc()).limit(min(max(limit, 1), 100))
    ))
    names = {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_({r.user_id for r in rows})))}
    return [SheetImportHistory(
        id=r.id, created_at=r.created_at, method=r.method, status=r.status, by=names.get(r.user_id),
        changes=(r.report or {}).get("changes", []), error=r.error.split(": ", 1)[-1] if r.error else "",
    ) for r in rows]
