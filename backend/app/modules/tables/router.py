"""Random tables for encounters, weather and rumours. DMs only: players see what comes of a roll
(a rumour lead, an encounter in play), never the tables."""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, get_membership, require
from app.modules.campaigns.models import Role
from app.modules.hubs.models import Hub, Lead, LeadKind
from app.modules.maps.hexgrid import distance
from app.modules.maps.models import HexCell, HexMap, TileDefinition
from app.modules.tables.models import RandomRoll, RandomTable
from app.modules.tables.service import expand, happens, matches_terrain, pick
from app.modules.users.models import User

router = APIRouter(tags=["random tables"])

Kind = Literal["encounter", "weather", "rumour", "other"]


class Entry(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    weight: int = Field(1, ge=0, le=1000)


class TableIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: Kind = "encounter"
    description: str = Field("", max_length=5000)
    chance: int = Field(100, ge=1, le=100)
    entries: list[Entry] = Field(default_factory=list, max_length=500)
    terrains: list[str] = Field(default_factory=list, max_length=40)
    hub_id: uuid.UUID | None = None
    hub_radius: int = Field(3, ge=0, le=50)


class TableOut(TableIn):
    id: uuid.UUID
    hub_name: str | None = None


class RollIn(BaseModel):
    map_id: uuid.UUID | None = None
    q: int | None = None
    r: int | None = None


class HexRollIn(BaseModel):
    map_id: uuid.UUID
    q: int
    r: int
    kinds: list[Kind] = Field(default_factory=lambda: ["encounter", "weather"])


class RollOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    table_id: uuid.UUID | None
    table_name: str
    kind: str
    result: str
    map_id: uuid.UUID | None
    q: int | None
    r: int | None
    hex_label: str | None = None
    rolled_by: str | None
    lead_id: uuid.UUID | None


class RumourIn(BaseModel):
    title: str = Field("", max_length=160)
    hub_id: uuid.UUID | None = None
    known: bool = False


def _dm(db: Session, campaign_id: uuid.UUID, user: User) -> None:
    require(get_membership(db, campaign_id, user), Role.dm)


def _check_hub(db: Session, campaign_id: uuid.UUID, hub_id: uuid.UUID | None) -> None:
    if hub_id and ((h := db.get(Hub, hub_id)) is None or h.campaign_id != campaign_id):
        raise HTTPException(422, "Unknown hub")


def _tables_out(db: Session, ts: list[RandomTable]) -> list[TableOut]:
    hubs = {h.id: h.name for h in db.scalars(select(Hub).where(Hub.id.in_({t.hub_id for t in ts if t.hub_id})))}
    return [TableOut(id=t.id, name=t.name, kind=t.kind, description=t.description, chance=t.chance,
                     entries=[Entry(**e) for e in t.entries or []], terrains=t.terrains or [], hub_id=t.hub_id,
                     hub_radius=t.hub_radius, hub_name=hubs.get(t.hub_id)) for t in ts]


def _rolls_out(db: Session, rolls: list[RandomRoll]) -> list[RollOut]:
    users = {u.id: u.display_name for u in db.scalars(select(User).where(
        User.id.in_({x.rolled_by_id for x in rolls if x.rolled_by_id})))}
    labels: dict[tuple, str] = {}
    keys = {(x.map_id, x.q, x.r) for x in rolls if x.map_id}
    for mid in {k[0] for k in keys}:
        for c in db.scalars(select(HexCell).where(HexCell.map_id == mid, HexCell.label != "")):
            labels[(mid, c.q, c.r)] = c.label
    return [RollOut(id=x.id, created_at=x.created_at, table_id=x.table_id, table_name=x.table_name, kind=x.kind,
                    result=x.result, map_id=x.map_id, q=x.q, r=x.r, hex_label=labels.get((x.map_id, x.q, x.r)),
                    rolled_by=users.get(x.rolled_by_id), lead_id=x.lead_id) for x in rolls]


def _clean(body: TableIn) -> dict:
    d = body.model_dump()
    d["terrains"] = sorted({t.strip() for t in body.terrains if t.strip()})
    d["entries"] = [e.model_dump() for e in body.entries]
    return d


@router.get("/campaigns/{campaign_id}/random-tables", response_model=list[TableOut])
def list_tables(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> list[TableOut]:
    _dm(db, campaign_id, user)
    return _tables_out(db, list(db.scalars(select(RandomTable).where(RandomTable.campaign_id == campaign_id)
                                           .order_by(RandomTable.kind, RandomTable.name))))


@router.post("/campaigns/{campaign_id}/random-tables", response_model=TableOut, status_code=201)
def create_table(campaign_id: uuid.UUID, body: TableIn, user: CurrentUser, db: DB) -> TableOut:
    _dm(db, campaign_id, user)
    _check_hub(db, campaign_id, body.hub_id)
    t = RandomTable(campaign_id=campaign_id, **_clean(body))
    db.add(t)
    db.flush()
    audit(db, "random_table.create", actor_id=user.id, campaign_id=campaign_id, target_type="random_table",
          target_id=t.id, name=t.name)
    db.commit()
    return _tables_out(db, [t])[0]


def _table(db: Session, table_id: uuid.UUID, user: User) -> RandomTable:
    t = db.get(RandomTable, table_id)
    if t is None:
        raise HTTPException(404, "Table not found")
    _dm(db, t.campaign_id, user)
    return t


@router.put("/random-tables/{table_id}", response_model=TableOut)
def update_table(table_id: uuid.UUID, body: TableIn, user: CurrentUser, db: DB) -> TableOut:
    t = _table(db, table_id, user)
    _check_hub(db, t.campaign_id, body.hub_id)
    for k, v in _clean(body).items():
        setattr(t, k, v)
    audit(db, "random_table.update", actor_id=user.id, campaign_id=t.campaign_id, target_type="random_table",
          target_id=t.id)
    db.commit()
    return _tables_out(db, [t])[0]


@router.delete("/random-tables/{table_id}", status_code=204)
def delete_table(table_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    t = _table(db, table_id, user)
    audit(db, "random_table.delete", actor_id=user.id, campaign_id=t.campaign_id, target_type="random_table",
          target_id=t.id, name=t.name)
    db.delete(t)
    db.commit()


def _lookup(db: Session, campaign_id: uuid.UUID):
    def find(name: str) -> list[dict] | None:
        t = db.scalars(select(RandomTable).where(RandomTable.campaign_id == campaign_id,
                                                 func.lower(RandomTable.name) == name.lower())).first()
        return t.entries if t else None
    return find


def _roll(db: Session, t: RandomTable, user: User, map_id=None, q=None, r=None) -> RandomRoll:
    result = expand(pick(t.entries or []), _lookup(db, t.campaign_id)) if happens(t.chance) else ""
    x = RandomRoll(campaign_id=t.campaign_id, table_id=t.id, table_name=t.name, kind=t.kind, result=result,
                   map_id=map_id, q=q, r=r, rolled_by_id=user.id)
    db.add(x)
    return x


def _check_hex(db: Session, campaign_id: uuid.UUID, map_id, q, r) -> HexMap | None:
    if map_id is None:
        return None
    m = db.get(HexMap, map_id)
    if m is None or m.campaign_id != campaign_id or q is None or r is None:
        raise HTTPException(422, "Unknown map or hex")
    return m


@router.post("/random-tables/{table_id}/roll", response_model=RollOut)
def roll_table(table_id: uuid.UUID, body: RollIn, user: CurrentUser, db: DB) -> RollOut:
    t = _table(db, table_id, user)
    _check_hex(db, t.campaign_id, body.map_id, body.q, body.r)
    x = _roll(db, t, user, body.map_id, body.q, body.r)
    db.commit()
    return _rolls_out(db, [x])[0]


@router.post("/campaigns/{campaign_id}/random-tables/roll-hex", response_model=list[RollOut])
def roll_hex(campaign_id: uuid.UUID, body: HexRollIn, user: CurrentUser, db: DB) -> list[RollOut]:
    """Roll every table that fits a hex: its terrain, and any hub whose area it is in. A hub's own
    table wins over a general one of the same kind, so the woods round a town can have their own."""
    _dm(db, campaign_id, user)
    _check_hex(db, campaign_id, body.map_id, body.q, body.r)
    cell = db.scalars(select(HexCell).where(HexCell.map_id == body.map_id, HexCell.q == body.q,
                                            HexCell.r == body.r)).first()
    tile = db.get(TileDefinition, cell.tile_id) if cell and cell.tile_id else None
    hub_hexes = {h.id: db.get(HexCell, h.hex_id) for h in db.scalars(select(Hub).where(
        Hub.campaign_id == campaign_id, Hub.hex_id.is_not(None)))}
    by_kind: dict[str, list[RandomTable]] = {}
    for t in db.scalars(select(RandomTable).where(RandomTable.campaign_id == campaign_id,
                                                  RandomTable.kind.in_(body.kinds)).order_by(RandomTable.name)):
        if not matches_terrain(t.terrains or [], tile.key if tile else None, tile.category if tile else None):
            continue
        if t.hub_id:
            hx = hub_hexes.get(t.hub_id)
            if hx is None or hx.map_id != body.map_id or distance((hx.q, hx.r), (body.q, body.r)) > t.hub_radius:
                continue
        by_kind.setdefault(t.kind, []).append(t)
    picked = []
    for ts in by_kind.values():
        local = [t for t in ts if t.hub_id]
        picked += local or ts
    rolls = [_roll(db, t, user, body.map_id, body.q, body.r) for t in picked]
    db.commit()
    return _rolls_out(db, rolls)


@router.get("/campaigns/{campaign_id}/random-rolls", response_model=list[RollOut])
def list_rolls(campaign_id: uuid.UUID, user: CurrentUser, db: DB, limit: int = 50) -> list[RollOut]:
    _dm(db, campaign_id, user)
    return _rolls_out(db, list(db.scalars(select(RandomRoll).where(RandomRoll.campaign_id == campaign_id)
                                          .order_by(RandomRoll.created_at.desc()).limit(min(max(limit, 1), 200)))))


@router.post("/random-rolls/{roll_id}/rumour", response_model=RollOut)
def make_rumour(roll_id: uuid.UUID, body: RumourIn, user: CurrentUser, db: DB) -> RollOut:
    """Turn a rolled rumour into a rumour lead, secret until a DM marks it known (or known now)."""
    x = db.get(RandomRoll, roll_id)
    if x is None:
        raise HTTPException(404, "Roll not found")
    _dm(db, x.campaign_id, user)
    if not x.result:
        raise HTTPException(409, "Nothing came up on this roll")
    if x.lead_id:
        raise HTTPException(409, "This roll is already a rumour")
    _check_hub(db, x.campaign_id, body.hub_id)
    title = body.title.strip() or (x.result if len(x.result) <= 80 else x.result[:77].rstrip() + "…")
    lead = Lead(campaign_id=x.campaign_id, hub_id=body.hub_id, kind=LeadKind.rumour.value, title=title,
                body=x.result, created_by_id=user.id, known_at=utcnow() if body.known else None)
    db.add(lead)
    db.flush()
    x.lead_id = lead.id
    audit(db, "lead.create", actor_id=user.id, campaign_id=x.campaign_id, target_type="lead", target_id=lead.id,
          source="random_roll")
    db.commit()
    return _rolls_out(db, [x])[0]
