"""Ability score and hit point rolls made in Marches, so everyone can trust them.

Ability scores: one roll per character, six times the campaign's formula (4d6kh3 by default).
Hit points: one roll per level from level 2, using the class's hit die plus a bonus the player
states (usually their Constitution modifier), minimum 1. Each roll is posted to Discord when the
campaign is linked: to the rolls channel if one is set, otherwise to the character's forum thread.
A DM can void a roll, which lets the player roll again; voided rolls stay on record.
"""

import re
import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, Membership, require
from app.core.events import publish
from app.modules.campaigns.models import Campaign, Role
from app.modules.characters import dice
from app.modules.characters.models import Character, CharacterRoll, CharacterStatus, RollKind
from app.modules.characters.progress import levels
from app.modules.characters.router import _can_edit, _load, hidden
from app.modules.discord.outbox import cfg, enqueue
from app.modules.users.models import User

router = APIRouter(tags=["characters"])

STAT_SETS = 6
ABILITY_NAMES = ("Str", "Dex", "Con", "Int", "Wis", "Cha")
# Hit dice by class, 5e (2014 and 2024 alike).
HIT_DICE = {
    "barbarian": 12,
    "fighter": 10, "paladin": 10, "ranger": 10,
    "artificer": 8, "bard": 8, "cleric": 8, "druid": 8, "monk": 8, "rogue": 8, "warlock": 8,
    "sorcerer": 6, "wizard": 6,
}
ROLLABLE = (CharacterStatus.pending.value, CharacterStatus.rejected.value, CharacterStatus.active.value)


class RollOut(BaseModel):
    id: uuid.UUID
    character_id: uuid.UUID
    kind: Literal["stats", "hp"]
    level: int
    formula: str
    detail: dict[str, Any]
    total: int
    created_at: datetime
    rolled_by: str | None
    voided_at: datetime | None
    void_reason: str


class RollsOut(BaseModel):
    rolls: list[RollOut]  # newest first, voided ones included
    stat_formula: str  # empty when the campaign doesn't roll ability scores here
    hp_rolls: bool
    level: int
    classes: list[dict[str, Any]]  # [{"name": "Fighter", "die": 10}] parsed from the character's class
    can_roll: bool
    can_void: bool


class HpRollIn(BaseModel):
    level: int = Field(ge=2, le=20)
    class_name: str = Field(default="", max_length=60)
    die: Literal[6, 8, 10, 12] | None = None  # only for classes Marches doesn't know
    bonus: int = Field(default=0, ge=-5, le=20)


class VoidIn(BaseModel):
    reason: str = Field(default="", max_length=300)


def class_dice(char_class: str) -> list[dict[str, Any]]:
    """'Fighter 3 / Rogue 1' -> [{"name": "Fighter", "die": 10}, {"name": "Rogue", "die": 8}]."""
    out = []
    for part in re.split(r"[/,;&+]", char_class or ""):
        name = re.sub(r"\d+", "", part).strip()
        if not name:
            continue
        key = name.split()[0].lower() if name.split() else ""
        die = HIT_DICE.get(key) or next((d for k, d in HIT_DICE.items() if k in name.lower()), None)
        out.append({"name": name, "die": die})
    return out


def _out(r: CharacterRoll, names: dict) -> RollOut:
    return RollOut(
        id=r.id, character_id=r.character_id, kind=r.kind, level=r.level, formula=r.formula, detail=r.detail,
        total=r.total, created_at=r.created_at, rolled_by=names.get(r.user_id), voided_at=r.voided_at,
        void_reason=r.void_reason,
    )


def _level(db: Session, m: Membership, c: Character) -> int:
    return levels(db, m.campaign, [c])[c.id]


def _may_see(c: Character, m: Membership, kind: str) -> bool:
    if _can_edit(c, m):
        return True
    section = "abilities" if kind == RollKind.stats.value else "combat"
    return section not in hidden(c)


def _announce(db: Session, c: Character, text: str) -> None:
    """Post to the rolls channel, or else the character's own forum thread (a thread is a channel too)."""
    settings = cfg(db.get(Campaign, c.campaign_id))
    channel = settings.get("rolls_channel_id") or c.discord_thread_id
    if channel:
        enqueue(db, c.campaign_id, "post", payload={"channel_id": channel, "content": text[:1900]})


def _save(db: Session, roll: CharacterRoll) -> None:
    db.add(roll)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        what = "ability scores" if roll.kind == RollKind.stats.value else f"hit points for level {roll.level}"
        raise HTTPException(409, f"This character has already rolled {what}. A DM can void that roll.") from None


@router.get("/characters/{char_id}/rolls", response_model=RollsOut)
def list_rolls(char_id: uuid.UUID, user: CurrentUser, db: DB) -> RollsOut:
    c, m = _load(db, char_id, user)
    rows = [r for r in db.scalars(
        select(CharacterRoll).where(CharacterRoll.character_id == c.id).order_by(CharacterRoll.created_at.desc())
    ) if _may_see(c, m, r.kind)]
    ids = {r.user_id for r in rows if r.user_id}
    names = {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
    camp = m.campaign
    return RollsOut(
        rolls=[_out(r, names) for r in rows], stat_formula=camp.stat_roll_formula or "", hp_rolls=camp.hp_rolls,
        level=_level(db, m, c), classes=class_dice(c.char_class),
        can_roll=_can_edit(c, m) and c.status in ROLLABLE, can_void=m.is_dm,
    )


def _check_roller(c: Character, m: Membership) -> None:
    if not _can_edit(c, m):
        raise HTTPException(403, "Only the character's player or a DM can roll for it")
    if c.status not in ROLLABLE:
        raise HTTPException(409, "Retired, missing and fallen characters can't roll")


@router.post("/characters/{char_id}/rolls/stats", response_model=RollOut, status_code=201)
def roll_stats(char_id: uuid.UUID, user: CurrentUser, db: DB) -> RollOut:
    c, m = _load(db, char_id, user)
    _check_roller(c, m)
    if not m.campaign.stat_roll_formula:
        raise HTTPException(409, "This campaign doesn't roll ability scores in Marches")
    f = dice.parse(m.campaign.stat_roll_formula)
    sets = [dice.roll(f) for _ in range(STAT_SETS)]
    roll = CharacterRoll(
        campaign_id=c.campaign_id, character_id=c.id, user_id=user.id, kind=RollKind.stats.value, level=0,
        formula=str(f), detail={"sets": sets}, total=sum(s["total"] for s in sets),
    )
    _save(db, roll)
    scores = ", ".join(str(s["total"]) for s in sorted(sets, key=lambda s: -s["total"]))
    _announce(db, c, f"🎲 **{c.name}** rolled ability scores ({f}): **{scores}** (total {roll.total})"
                     f"{'' if c.owner_id == user.id else f' · rolled by {user.display_name}'}")
    audit(db, "character.roll", actor_id=user.id, campaign_id=c.campaign_id, target_type="character",
          target_id=c.id, kind="stats", total=roll.total)
    db.commit()
    publish(c.campaign_id, "characters.updated", character_id=c.id)
    return _out(roll, {user.id: user.display_name})


@router.post("/characters/{char_id}/rolls/hp", response_model=RollOut, status_code=201)
def roll_hp(char_id: uuid.UUID, body: HpRollIn, user: CurrentUser, db: DB) -> RollOut:
    c, m = _load(db, char_id, user)
    _check_roller(c, m)
    if not m.campaign.hp_rolls:
        raise HTTPException(409, "This campaign doesn't roll hit points in Marches")
    level = _level(db, m, c)
    if body.level > level:
        raise HTTPException(409, f"{c.name} is level {level}: roll for level {body.level} once they reach it")
    classes = class_dice(c.char_class)
    chosen = next((x for x in classes if x["name"].lower() == body.class_name.strip().lower()), None)
    if chosen is None and body.class_name.strip():
        raise HTTPException(422, f"{c.name}'s class doesn't include {body.class_name}")
    if chosen is None and len(classes) == 1:
        chosen = classes[0]
    die = (chosen or {}).get("die") or body.die
    if die is None:
        raise HTTPException(422, "Pick the hit die for this class (d6, d8, d10 or d12)")
    rolled = dice.die(die)
    total = max(1, rolled + body.bonus)
    roll = CharacterRoll(
        campaign_id=c.campaign_id, character_id=c.id, user_id=user.id, kind=RollKind.hp.value, level=body.level,
        formula=f"1d{die}{body.bonus:+d}" if body.bonus else f"1d{die}",
        detail={"class": (chosen or {}).get("name", ""), "die": die, "roll": rolled, "bonus": body.bonus},
        total=total,
    )
    _save(db, roll)
    cls = f" {chosen['name']}" if chosen else ""
    bonus = f" {body.bonus:+d}" if body.bonus else ""
    _announce(db, c, f"❤️ **{c.name}** rolled hit points for level {body.level}{cls}: d{die} → {rolled}{bonus}"
                     f" = **{total} HP**{'' if c.owner_id == user.id else f' · rolled by {user.display_name}'}")
    audit(db, "character.roll", actor_id=user.id, campaign_id=c.campaign_id, target_type="character",
          target_id=c.id, kind="hp", level=body.level, total=total)
    db.commit()
    publish(c.campaign_id, "characters.updated", character_id=c.id)
    return _out(roll, {user.id: user.display_name})


@router.post("/rolls/{roll_id}/void", response_model=RollOut)
def void_roll(roll_id: uuid.UUID, body: VoidIn, user: CurrentUser, db: DB) -> RollOut:
    r = db.get(CharacterRoll, roll_id)
    if r is None:
        raise HTTPException(404, "Roll not found")
    c, m = _load(db, r.character_id, user)
    require(m, Role.dm)
    if r.voided_at is None:
        r.voided_at, r.voided_by_id, r.void_reason = utcnow(), user.id, body.reason.strip()
        what = "ability scores" if r.kind == RollKind.stats.value else f"level {r.level} hit points"
        _announce(db, c, f"↩️ {user.display_name} voided **{c.name}**'s {what} roll ({r.total})"
                         f"{f': {r.void_reason}' if r.void_reason else ''}. They can roll again.")
        audit(db, "character.roll.void", actor_id=user.id, campaign_id=c.campaign_id, target_type="character",
              target_id=c.id, roll_id=r.id, reason=r.void_reason)
        db.commit()
        publish(c.campaign_id, "characters.updated", character_id=c.id)
    names = {u.id: u.display_name for u in db.scalars(select(User).where(User.id == r.user_id))} if r.user_id else {}
    return _out(r, names)
