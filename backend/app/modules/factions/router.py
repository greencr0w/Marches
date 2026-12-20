"""Factions and each character's standing with them."""

import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.deps import DB, CurrentUser, Membership, get_membership, require
from app.core.events import publish
from app.modules.adventures.models import Adventure, Signup, SignupStatus
from app.modules.campaigns.models import Role
from app.modules.characters.models import Character
from app.modules.factions.models import DEFAULT_RANKS, Faction, ReputationEntry
from app.modules.factions.service import rank_of, scores
from app.modules.notifications.service import flush_events, notify
from app.modules.users.models import User
from app.modules.wiki.models import WikiPage

router = APIRouter(tags=["factions"])


class Rank(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    min: int = Field(ge=-1000, le=1000)
    price_percent: int = Field(100, ge=10, le=500)


class FactionIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    summary: str = Field("", max_length=5000)
    wiki_page_id: uuid.UUID | None = None
    visible: bool = True
    ranks: list[Rank] = Field(default_factory=lambda: [Rank(**r) for r in DEFAULT_RANKS], min_length=1, max_length=12)

    @field_validator("ranks")
    @classmethod
    def _sorted(cls, v: list[Rank]) -> list[Rank]:
        v = sorted(v, key=lambda r: r.min)
        if len({r.min for r in v}) != len(v):
            raise ValueError("Each rank needs its own starting standing")
        return v


class FactionPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    summary: str | None = Field(None, max_length=5000)
    wiki_page_id: uuid.UUID | None = None
    visible: bool | None = None
    ranks: list[Rank] | None = Field(None, min_length=1, max_length=12)

    @field_validator("ranks")
    @classmethod
    def _sorted(cls, v: list[Rank] | None) -> list[Rank] | None:
        return None if v is None else FactionIn._sorted(v)


class StandingOut(BaseModel):
    character_id: uuid.UUID
    character_name: str
    owner_name: str | None
    score: int
    rank: str


class FactionOut(BaseModel):
    id: uuid.UUID
    name: str
    summary: str
    wiki_page_id: uuid.UUID | None
    visible: bool
    ranks: list[Rank]
    # Players: their own characters; DMs: every character with a recorded standing.
    standings: list[StandingOut]


class ChangeIn(BaseModel):
    amount: int = Field(ge=-1000, le=1000)
    reason: str = Field(min_length=1, max_length=500)
    character_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    # With no characters given, everyone who attended this adventure.
    adventure_id: uuid.UUID | None = None


class EntryOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    faction_id: uuid.UUID
    faction_name: str
    character_id: uuid.UUID
    amount: int
    reason: str
    adventure_id: uuid.UUID | None
    author_name: str | None


class CharacterStanding(BaseModel):
    faction_id: uuid.UUID
    faction_name: str
    visible: bool
    score: int
    rank: str
    price_percent: int


class CharacterReputation(BaseModel):
    standings: list[CharacterStanding]
    history: list[EntryOut]


def _faction(db: Session, faction_id: uuid.UUID, user: User, dm: bool = False) -> tuple[Faction, Membership]:
    f = db.get(Faction, faction_id)
    if f is None:
        raise HTTPException(404, "Faction not found")
    m = get_membership(db, f.campaign_id, user)
    if not (f.visible or m.is_dm):
        raise HTTPException(404, "Faction not found")
    if dm:
        require(m, Role.dm)
    return f, m


def _check_page(db: Session, campaign_id: uuid.UUID, page_id: uuid.UUID | None) -> None:
    if page_id and db.scalar(select(WikiPage.id).where(WikiPage.id == page_id, WikiPage.campaign_id == campaign_id)) is None:
        raise HTTPException(422, "Unknown wiki page")


def _out(db: Session, m: Membership, factions: list[Faction]) -> list[FactionOut]:
    if m.is_dm:
        cids = set(db.scalars(select(ReputationEntry.character_id).where(
            ReputationEntry.faction_id.in_([f.id for f in factions]))))
    else:
        cids = set(db.scalars(select(Character.id).where(Character.campaign_id == m.campaign.id,
                                                          Character.owner_id == m.user.id)))
    chars = {c.id: c for c in db.scalars(select(Character).where(Character.id.in_(cids)))} if cids else {}
    owners = {u.id: u.display_name for u in db.scalars(select(User).where(
        User.id.in_({c.owner_id for c in chars.values() if c.owner_id})))} if chars else {}
    sc = scores(db, [f.id for f in factions], list(chars))
    out = []
    for f in factions:
        rows = [StandingOut(character_id=c.id, character_name=c.name, owner_name=owners.get(c.owner_id),
                            score=sc.get((f.id, c.id), 0), rank=rank_of(f, sc.get((f.id, c.id), 0))["name"])
                for c in chars.values() if m.is_dm is False or (f.id, c.id) in sc]
        rows.sort(key=lambda s: (-s.score, s.character_name.casefold()))
        out.append(FactionOut(id=f.id, name=f.name, summary=f.summary, wiki_page_id=f.wiki_page_id, visible=f.visible,
                              ranks=[Rank(**r) for r in f.ranks or []], standings=rows))
    return out


@router.get("/campaigns/{campaign_id}/factions", response_model=list[FactionOut])
def list_factions(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> list[FactionOut]:
    m = get_membership(db, campaign_id, user)
    stmt = select(Faction).where(Faction.campaign_id == campaign_id)
    if not m.is_dm:
        stmt = stmt.where(Faction.visible.is_(True))
    return _out(db, m, list(db.scalars(stmt.order_by(Faction.name))))


@router.post("/campaigns/{campaign_id}/factions", response_model=FactionOut, status_code=201)
def create_faction(campaign_id: uuid.UUID, body: FactionIn, user: CurrentUser, db: DB) -> FactionOut:
    m = get_membership(db, campaign_id, user)
    require(m, Role.dm)
    _check_page(db, campaign_id, body.wiki_page_id)
    f = Faction(campaign_id=campaign_id, **body.model_dump(exclude={"ranks"}), ranks=[r.model_dump() for r in body.ranks])
    db.add(f)
    db.flush()
    audit(db, "faction.create", actor_id=user.id, campaign_id=campaign_id, target_type="faction", target_id=f.id, name=f.name)
    db.commit()
    return _out(db, m, [f])[0]


@router.patch("/factions/{faction_id}", response_model=FactionOut)
def update_faction(faction_id: uuid.UUID, body: FactionPatch, user: CurrentUser, db: DB) -> FactionOut:
    f, m = _faction(db, faction_id, user, dm=True)
    changes = body.model_dump(exclude_unset=True)
    if "wiki_page_id" in changes:
        _check_page(db, f.campaign_id, changes["wiki_page_id"])
    if changes.get("ranks") is not None:
        changes["ranks"] = [r.model_dump() if isinstance(r, Rank) else r for r in body.ranks]
    for k, v in changes.items():
        if v is None and k in ("name", "summary", "visible", "ranks"):
            continue
        setattr(f, k, v)
    audit(db, "faction.update", actor_id=user.id, campaign_id=f.campaign_id, target_type="faction", target_id=f.id,
          fields=sorted(changes))
    db.commit()
    return _out(db, m, [f])[0]


@router.delete("/factions/{faction_id}", status_code=204)
def delete_faction(faction_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    """Deletes the faction and every standing with it. Adventures that required it no longer do."""
    f, _m = _faction(db, faction_id, user, dm=True)
    audit(db, "faction.delete", actor_id=user.id, campaign_id=f.campaign_id, target_type="faction", target_id=f.id,
          name=f.name)
    db.delete(f)
    db.commit()


@router.post("/factions/{faction_id}/reputation", response_model=FactionOut, status_code=201)
def change_reputation(faction_id: uuid.UUID, body: ChangeIn, user: CurrentUser, db: DB) -> FactionOut:
    """Raise or lower standing for some characters, or for everyone who attended an adventure."""
    f, m = _faction(db, faction_id, user, dm=True)
    ids = list(dict.fromkeys(body.character_ids))
    if body.adventure_id:
        adv = db.get(Adventure, body.adventure_id)
        if adv is None or adv.campaign_id != f.campaign_id:
            raise HTTPException(422, "Unknown adventure")
        if not ids:
            ids = list(db.scalars(select(Signup.character_id).where(
                Signup.adventure_id == adv.id, Signup.status == SignupStatus.attended.value)))
    if not ids:
        raise HTTPException(422, "Choose characters, or an adventure someone attended")
    chars = list(db.scalars(select(Character).where(Character.id.in_(ids), Character.campaign_id == f.campaign_id)))
    if len(chars) != len(ids):
        raise HTTPException(422, "Unknown character")
    if body.amount == 0:
        raise HTTPException(422, "A change of 0 changes nothing")
    before = scores(db, [f.id], ids)
    for c in chars:
        db.add(ReputationEntry(campaign_id=f.campaign_id, faction_id=f.id, character_id=c.id, amount=body.amount,
                               reason=body.reason, adventure_id=body.adventure_id, author_id=user.id))
        old = before.get((f.id, c.id), 0)
        new_rank, old_rank = rank_of(f, old + body.amount)["name"], rank_of(f, old)["name"]
        if f.visible:
            moved = "rose" if body.amount > 0 else "fell"
            text = f"{c.name}'s standing with {f.name} {moved} by {abs(body.amount)}: {body.reason}"
            if new_rank != old_rank:
                text += f" They are now {new_rank}."
            notify(db, c.owner_id, f.campaign_id, "reputation.change", text, f"/c/{f.campaign_id}/characters/{c.id}",
                   faction_id=f.id, character_id=c.id)
    audit(db, "reputation.change", actor_id=user.id, campaign_id=f.campaign_id, target_type="faction", target_id=f.id,
          amount=body.amount, characters=[str(i) for i in ids], reason=body.reason)
    db.commit()
    flush_events(db)
    publish(f.campaign_id, "factions.updated")
    return _out(db, m, [f])[0]


@router.get("/characters/{character_id}/reputation", response_model=CharacterReputation)
def character_reputation(character_id: uuid.UUID, user: CurrentUser, db: DB) -> CharacterReputation:
    """A character's standing with each faction and the history behind it (its player and DMs only)."""
    c = db.get(Character, character_id)
    if c is None:
        raise HTTPException(404, "Character not found")
    m = get_membership(db, c.campaign_id, user)
    if not (m.is_dm or c.owner_id == user.id):
        raise HTTPException(404, "Character not found")
    stmt = select(Faction).where(Faction.campaign_id == c.campaign_id)
    if not m.is_dm:
        stmt = stmt.where(Faction.visible.is_(True))
    factions = {f.id: f for f in db.scalars(stmt.order_by(Faction.name))}
    sc = scores(db, list(factions), [c.id])
    standings = []
    for f in factions.values():
        n = sc.get((f.id, c.id), 0)
        r = rank_of(f, n)
        standings.append(CharacterStanding(faction_id=f.id, faction_name=f.name, visible=f.visible, score=n,
                                           rank=r["name"], price_percent=r.get("price_percent", 100)))
    entries = list(db.scalars(select(ReputationEntry).where(
        ReputationEntry.character_id == c.id, ReputationEntry.faction_id.in_(list(factions)))
        .order_by(ReputationEntry.created_at.desc()).limit(200))) if factions else []
    authors = {u.id: u.display_name for u in db.scalars(select(User).where(
        User.id.in_({e.author_id for e in entries if e.author_id})))} if entries else {}
    history = [EntryOut(id=e.id, created_at=e.created_at, faction_id=e.faction_id, faction_name=factions[e.faction_id].name,
                        character_id=e.character_id, amount=e.amount, reason=e.reason, adventure_id=e.adventure_id,
                        author_name=authors.get(e.author_id)) for e in entries]
    return CharacterReputation(standings=standings, history=history)
