import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import lock_key, utcnow
from app.core.deps import DB, CurrentUser, Membership, get_membership, require
from app.core.events import publish
from app.modules.campaigns.models import CampaignMember, Role
from app.modules.characters.models import (
    COUNTS_TOWARD_LIMIT,
    HIDEABLE,
    PUBLIC_STATUSES,
    AttributeKind,
    Character,
    CharacterAttributeDef,
    CharacterStatus,
)
from app.modules.characters.progress import level_from_balance
from app.modules.characters.schemas import (
    AttributeDefIn,
    AttributeDefOut,
    AttributeDefPatch,
    CharacterIn,
    CharacterOut,
    CharacterPatch,
    LocationIn,
    ReviewIn,
    StatusIn,
)
from app.modules.characters.sheets import apply_import
from app.modules.discord.outbox import enqueue
from app.modules.ledger.models import XP
from app.modules.ledger.service import balances
from app.modules.media.models import MediaFile
from app.modules.users.models import User

router = APIRouter(tags=["characters"])

EDITABLE_BEFORE_APPROVAL = (CharacterStatus.pending.value, CharacterStatus.rejected.value)


# ---- helpers ----------------------------------------------------------------


def _can_edit(c: Character, m: Membership) -> bool:
    return m.is_dm or c.owner_id == m.user.id


def _visible(c: Character, m: Membership) -> bool:
    return c.status in PUBLIC_STATUSES or m.is_dm or c.owner_id == m.user.id


def to_out(db: Session, m: Membership, chars: list[Character]) -> list[CharacterOut]:
    bal = balances(db, chars)
    owner_ids = {c.owner_id for c in chars if c.owner_id}
    names = (
        {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_(owner_ids)))} if owner_ids else {}
    )
    from app.modules.hubs.models import Hub

    hub_ids = {c.location_hub_id for c in chars if c.location_hub_id}
    hubs = {h.id: h for h in db.scalars(select(Hub).where(Hub.id.in_(hub_ids)))} if hub_ids else {}
    hubs = {i: h.name for i, h in hubs.items() if m.is_dm or h.discovered_at is not None}
    out = []
    for c in chars:
        total = bal.get(c.id, {}).get(XP, c.starting_xp)
        out.append(
            CharacterOut(
                id=c.id, campaign_id=c.campaign_id, owner_id=c.owner_id,
                owner_name=names.get(c.owner_id) if c.owner_id else None, name=c.name, ancestry=c.ancestry,
                char_class=c.char_class, background=c.background,
                biography=c.biography if _can_edit(c, m) or "biography" not in hidden(c) else "",
                sheet_url=c.sheet_url,
                portrait_id=c.portrait_id, status=c.status, is_placeholder=c.is_placeholder,
                starting_xp=c.starting_xp, starting_gold=c.starting_gold, xp=total,
                level=level_from_balance(m.campaign, c, bal.get(c.id, {XP: c.starting_xp})),
                balances=bal.get(c.id) if _can_edit(c, m) else None,
                attributes=c.attributes or {}, sheet_provider=c.sheet_provider or "",
                sheet_synced_at=c.sheet_synced_at,
                sheet=visible_sheet(c, full=_can_edit(c, m)),
                hidden_sections=hidden(c) if _can_edit(c, m) else [],
                sheet_report=(c.system_data or {}).get("sheet_report") if _can_edit(c, m) else None,
                sheet_review=(c.system_data or {}).get("sheet_review") if _can_edit(c, m) else None,
                review_note=c.review_note if _can_edit(c, m) else "",
                approved_at=c.approved_at, created_at=c.created_at, can_edit=_can_edit(c, m),
                can_review=m.is_dm and c.status == CharacterStatus.pending.value,
                location_hub_id=c.location_hub_id if c.location_hub_id in hubs else None,
                location_hub_name=hubs.get(c.location_hub_id),
            )
        )
    return out


def hidden(c: Character) -> list[str]:
    return [s for s in (c.hidden_sections or []) if s in HIDEABLE]


# Sheet keys only the owner and DMs see: the import's notes for the DM, not the character.
_PRIVATE_SHEET_KEYS = ("warnings", "homebrew")


def visible_sheet(c: Character, full: bool) -> dict[str, Any] | None:
    """The imported sheet as this viewer may see it. Owners and DMs get all of it; other players get
    it without the sections the owner hid. Enforced here so the API never sends hidden parts."""
    sheet = (c.system_data or {}).get("sheet")
    if not sheet or full:
        return sheet
    drop = set(_PRIVATE_SHEET_KEYS)
    for section in hidden(c):
        drop.update(HIDEABLE[section])
    return {k: v for k, v in sheet.items() if k not in drop}


def _load(db: Session, char_id: uuid.UUID, user: User) -> tuple[Character, Membership]:
    c = db.get(Character, char_id)
    if c is None:
        raise HTTPException(404, "Character not found")
    m = get_membership(db, c.campaign_id, user)
    if not _visible(c, m):
        raise HTTPException(404, "Character not found")
    return c, m


def _check_attributes(
    db: Session, campaign_id: uuid.UUID, values: dict[str, Any], *, is_dm: bool, creating: bool,
    existing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    defs = {d.key: d for d in db.scalars(
        select(CharacterAttributeDef).where(CharacterAttributeDef.campaign_id == campaign_id)
    )}
    out = dict(existing or {})
    for k, v in values.items():
        d = defs.get(k)
        if d is None:
            raise HTTPException(422, f"Unknown attribute '{k}'")
        if not d.player_editable and not is_dm:
            if creating:
                continue  # silently ignore; a DM fills it in
            raise HTTPException(403, f"Only DMs can set '{d.label}'")
        if v is None or v == "":
            out.pop(k, None)
            continue
        ok = {
            AttributeKind.text: isinstance(v, str) and len(v) <= 2000,
            AttributeKind.number: isinstance(v, (int, float)) and not isinstance(v, bool),
            AttributeKind.boolean: isinstance(v, bool),
            AttributeKind.select: isinstance(v, str) and v in d.options,
        }[AttributeKind(d.kind)]
        if not ok:
            raise HTTPException(422, f"Invalid value for '{d.label}'")
        out[k] = v
    if creating and not is_dm:
        missing = [d.label for d in defs.values() if d.required and d.player_editable and d.key not in out]
        if missing:
            raise HTTPException(422, f"Required: {', '.join(missing)}")
    return out


def _check_portrait(db: Session, campaign_id: uuid.UUID, portrait_id: uuid.UUID | None) -> None:
    if portrait_id is None:
        return
    mf = db.get(MediaFile, portrait_id)
    if mf is None or mf.campaign_id != campaign_id or mf.kind != "portrait":
        raise HTTPException(422, "Unknown portrait image")


def _check_member(db: Session, campaign_id: uuid.UUID, user_id: uuid.UUID) -> None:
    if db.scalar(select(CampaignMember.id).filter_by(campaign_id=campaign_id, user_id=user_id)) is None:
        raise HTTPException(422, "That user isn't a member of this campaign")


def _activate(c: Character, m: Membership) -> None:
    c.status = CharacterStatus.active.value
    c.approved_at = c.status_changed_at = utcnow()
    c.approved_by_id = m.user.id


# ---- characters -----------------------------------------------------------


@router.get("/campaigns/{campaign_id}/characters", response_model=list[CharacterOut])
def list_characters(
    campaign_id: uuid.UUID, user: CurrentUser, db: DB, status: str | None = None, mine: bool = False,
    q: str | None = None,
) -> list[CharacterOut]:
    m = get_membership(db, campaign_id, user)
    stmt = select(Character).where(Character.campaign_id == campaign_id)
    if not m.is_dm:
        stmt = stmt.where(or_(Character.status.in_(PUBLIC_STATUSES), Character.owner_id == user.id))
    if status:
        stmt = stmt.where(Character.status == status)
    if mine:
        stmt = stmt.where(Character.owner_id == user.id)
    if q:
        stmt = stmt.where(Character.name.ilike(f"%{q.strip()[:80]}%"))
    return to_out(db, m, list(db.scalars(stmt.order_by(Character.name))))


@router.get("/characters/{char_id}", response_model=CharacterOut)
def get_character(char_id: uuid.UUID, user: CurrentUser, db: DB) -> CharacterOut:
    c, m = _load(db, char_id, user)
    return to_out(db, m, [c])[0]


@router.post("/campaigns/{campaign_id}/characters", response_model=CharacterOut, status_code=201)
def create_character(campaign_id: uuid.UUID, body: CharacterIn, user: CurrentUser, db: DB) -> CharacterOut:
    m = get_membership(db, campaign_id, user)
    camp = m.campaign
    owner_id = user.id
    if body.is_placeholder or body.owner_id:
        require(m, Role.dm)
        if body.owner_id:
            _check_member(db, campaign_id, body.owner_id)
            owner_id = body.owner_id
    if not body.is_placeholder and camp.char_limit_per_player:
        lock_key(db, "char-limit", campaign_id, owner_id)  # two quick creates must not both pass the limit
        count = db.scalar(
            select(func.count()).select_from(Character).where(
                Character.campaign_id == campaign_id, Character.owner_id == owner_id,
                Character.is_placeholder.is_(False), Character.status.in_(COUNTS_TOWARD_LIMIT),
            )
        )
        if count >= camp.char_limit_per_player:
            raise HTTPException(409, f"Each player can have at most {camp.char_limit_per_player} active characters")
    _check_portrait(db, campaign_id, body.portrait_id)
    attrs = _check_attributes(db, campaign_id, body.attributes, is_dm=m.is_dm, creating=True)
    c = Character(
        campaign_id=campaign_id, owner_id=owner_id, name=body.name, ancestry=body.ancestry,
        char_class=body.char_class, background=body.background, biography=body.biography,
        sheet_url=body.sheet_url, portrait_id=body.portrait_id, is_placeholder=body.is_placeholder,
        attributes=attrs, starting_xp=camp.default_starting_xp, starting_gold=camp.default_starting_gold,
        status=CharacterStatus.pending.value,
    )
    if camp.char_auto_approve or body.is_placeholder or m.is_dm:
        _activate(c, m)  # DMs don't need to approve their own work
    db.add(c)
    db.flush()
    if body.import_id:
        apply_import(db, m, c, body.import_id)
    audit(db, "character.create", actor_id=user.id, campaign_id=campaign_id, target_type="character",
          target_id=c.id, name=c.name, status=c.status, placeholder=c.is_placeholder)
    enqueue(db, campaign_id, "character", c.id)
    db.commit()
    publish(campaign_id, "characters.updated", character_id=c.id)
    return to_out(db, m, [c])[0]


@router.put("/characters/{char_id}/location", response_model=CharacterOut)
def set_location(char_id: uuid.UUID, body: LocationIn, user: CurrentUser, db: DB) -> CharacterOut:
    """Where the character is staying: the hub they ended their session in. Players choose from the
    hubs they know; DMs from any."""
    from app.modules.hubs.models import Hub

    c = db.get(Character, char_id)
    if c is None:
        raise HTTPException(404, "Character not found")
    m = get_membership(db, c.campaign_id, user)
    if not _can_edit(c, m):
        raise HTTPException(404, "Character not found")
    if body.hub_id is not None:
        h = db.get(Hub, body.hub_id)
        if h is None or h.campaign_id != c.campaign_id or not (m.is_dm or h.discovered_at is not None):
            raise HTTPException(422, "Unknown hub")
    c.location_hub_id = body.hub_id
    audit(db, "character.location", actor_id=user.id, campaign_id=c.campaign_id, target_type="character",
          target_id=c.id, hub_id=str(body.hub_id) if body.hub_id else None)
    db.commit()
    publish(c.campaign_id, "characters.updated", character_id=c.id)
    return to_out(db, m, [c])[0]


@router.patch("/characters/{char_id}", response_model=CharacterOut)
def update_character(char_id: uuid.UUID, body: CharacterPatch, user: CurrentUser, db: DB) -> CharacterOut:
    c, m = _load(db, char_id, user)
    if not _can_edit(c, m):
        raise HTTPException(403, "You can't edit this character")
    changes = body.model_dump(exclude_unset=True)
    if {"owner_id", "starting_xp", "starting_gold"} & changes.keys():
        require(m, Role.dm)
    if ({"starting_xp", "starting_gold"} & changes.keys()) and c.status not in EDITABLE_BEFORE_APPROVAL:
        raise HTTPException(409, "Starting XP and gold are locked once a character is approved; use the ledger")
    if "owner_id" in changes and changes["owner_id"] is not None:
        _check_member(db, c.campaign_id, changes["owner_id"])
    if "portrait_id" in changes:
        _check_portrait(db, c.campaign_id, changes["portrait_id"])
    if "attributes" in changes:
        changes["attributes"] = _check_attributes(
            db, c.campaign_id, changes["attributes"] or {}, is_dm=m.is_dm, creating=False, existing=c.attributes
        )
    if "hidden_sections" in changes:
        changes["hidden_sections"] = sorted(set(changes["hidden_sections"] or []))
    for k, v in changes.items():
        setattr(c, k, v)
    if c.status == CharacterStatus.rejected.value and c.owner_id == user.id:
        c.status = CharacterStatus.pending.value  # fixing a returned character resubmits it
    audit(db, "character.update", actor_id=user.id, campaign_id=c.campaign_id, target_type="character",
          target_id=c.id, fields=sorted(changes))
    enqueue(db, c.campaign_id, "character", c.id)
    db.commit()
    publish(c.campaign_id, "characters.updated", character_id=c.id)
    return to_out(db, m, [c])[0]


@router.post("/characters/{char_id}/review", response_model=CharacterOut)
def review_character(char_id: uuid.UUID, body: ReviewIn, user: CurrentUser, db: DB) -> CharacterOut:
    c, m = _load(db, char_id, user)
    require(m, Role.dm)
    if c.status != CharacterStatus.pending.value:
        raise HTTPException(409, "Only characters awaiting approval can be reviewed")
    c.review_note = body.note
    if body.decision == "approve":
        if body.starting_xp is not None:
            c.starting_xp = body.starting_xp
        if body.starting_gold is not None:
            c.starting_gold = body.starting_gold
        _activate(c, m)
    else:
        c.status = CharacterStatus.rejected.value
        c.status_changed_at = utcnow()
    audit(db, f"character.{body.decision}", actor_id=user.id, campaign_id=c.campaign_id, target_type="character",
          target_id=c.id, starting_xp=c.starting_xp, starting_gold=c.starting_gold)
    enqueue(db, c.campaign_id, "character", c.id)
    db.commit()
    publish(c.campaign_id, "characters.updated", character_id=c.id)
    return to_out(db, m, [c])[0]


@router.post("/characters/{char_id}/status", response_model=CharacterOut)
def set_status(char_id: uuid.UUID, body: StatusIn, user: CurrentUser, db: DB) -> CharacterOut:
    """DMs move approved characters between active, retired, deceased and missing.
    Players may retire their own active characters."""
    c, m = _load(db, char_id, user)
    if c.status not in PUBLIC_STATUSES:
        raise HTTPException(409, "Approve the character first")
    own_retire = c.owner_id == user.id and c.status == CharacterStatus.active.value and body.status == "retired"
    if not (m.is_dm or own_retire):
        raise HTTPException(403, "Only a DM can change that")
    old = c.status
    c.status = body.status
    c.status_changed_at = utcnow()
    audit(db, "character.status", actor_id=user.id, campaign_id=c.campaign_id, target_type="character",
          target_id=c.id, old=old, new=body.status, note=body.note)
    enqueue(db, c.campaign_id, "character", c.id)
    db.commit()
    publish(c.campaign_id, "characters.updated", character_id=c.id)
    return to_out(db, m, [c])[0]


@router.delete("/characters/{char_id}", status_code=204)
def delete_character(char_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    """Only never-approved characters can be deleted. Approved ones keep their history: retire them instead."""
    c, m = _load(db, char_id, user)
    if not _can_edit(c, m):
        raise HTTPException(403, "You can't delete this character")
    if c.status not in EDITABLE_BEFORE_APPROVAL and not (m.is_dm and c.is_placeholder):
        raise HTTPException(409, "Approved characters can't be deleted; retire them instead")
    if c.discord_thread_id:
        enqueue(db, c.campaign_id, "archive", payload={"thread_id": c.discord_thread_id,
                                                       "note": f"{c.name} was withdrawn."})
    db.delete(c)
    audit(db, "character.delete", actor_id=user.id, campaign_id=c.campaign_id, target_type="character",
          target_id=c.id, name=c.name)
    db.commit()
    publish(c.campaign_id, "characters.updated", character_id=c.id)


# ---- custom attributes ------------------------------------------------------


@router.get("/campaigns/{campaign_id}/character-attributes", response_model=list[AttributeDefOut])
def list_attribute_defs(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> list[CharacterAttributeDef]:
    get_membership(db, campaign_id, user)
    return list(db.scalars(
        select(CharacterAttributeDef).where(CharacterAttributeDef.campaign_id == campaign_id)
        .order_by(CharacterAttributeDef.position, CharacterAttributeDef.label)
    ))


def _check_options(kind: str, options: list[str]) -> list[str]:
    opts = [o.strip() for o in options if o.strip()]
    if kind == AttributeKind.select.value and not opts:
        raise HTTPException(422, "A choice field needs at least one option")
    return opts if kind == AttributeKind.select.value else []


@router.post("/campaigns/{campaign_id}/character-attributes", response_model=AttributeDefOut, status_code=201)
def create_attribute_def(
    campaign_id: uuid.UUID, body: AttributeDefIn, user: CurrentUser, db: DB
) -> CharacterAttributeDef:
    require(get_membership(db, campaign_id, user), Role.admin)
    if db.scalar(select(CharacterAttributeDef.id).filter_by(campaign_id=campaign_id, key=body.key)):
        raise HTTPException(409, "A field with that key already exists")
    d = CharacterAttributeDef(campaign_id=campaign_id, **{**body.model_dump(),
                              "options": _check_options(body.kind, body.options)})
    db.add(d)
    db.flush()
    audit(db, "character.attribute.create", actor_id=user.id, campaign_id=campaign_id, target_type="attribute",
          target_id=d.id, key=d.key)
    db.commit()
    return d


@router.patch("/character-attributes/{def_id}", response_model=AttributeDefOut)
def update_attribute_def(def_id: uuid.UUID, body: AttributeDefPatch, user: CurrentUser, db: DB) -> CharacterAttributeDef:
    d = db.get(CharacterAttributeDef, def_id)
    if d is None:
        raise HTTPException(404, "Field not found")
    require(get_membership(db, d.campaign_id, user), Role.admin)
    changes = body.model_dump(exclude_unset=True)
    if "options" in changes:
        changes["options"] = _check_options(d.kind, changes["options"])
    for k, v in changes.items():
        setattr(d, k, v)
    audit(db, "character.attribute.update", actor_id=user.id, campaign_id=d.campaign_id, target_type="attribute",
          target_id=d.id, fields=sorted(changes))
    db.commit()
    return d


@router.delete("/character-attributes/{def_id}", status_code=204)
def delete_attribute_def(def_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    d = db.get(CharacterAttributeDef, def_id)
    if d is None:
        raise HTTPException(404, "Field not found")
    require(get_membership(db, d.campaign_id, user), Role.admin)
    db.delete(d)
    audit(db, "character.attribute.delete", actor_id=user.id, campaign_id=d.campaign_id, target_type="attribute",
          target_id=d.id, key=d.key)
    db.commit()
