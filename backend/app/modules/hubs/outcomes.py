"""Sessions that write the world: when closing a session, the DM records what it changed.

Recording an outcome also applies it: the hexes are revealed, hubs discovered, rumours and quests
made known or moved, and NPC pages noted as met. Each record stays with the adventure as history,
shown in its session summary to whoever may see the thing it names.
"""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, Membership
from app.core.events import publish
from app.modules.adventures.models import AdventureStatus
from app.modules.hubs.gating import announce_unlocked
from app.modules.hubs.models import Hub, Lead, LeadKind, OutcomeKind, SessionOutcome
from app.modules.maps.models import HexCell, HexMap, Visibility
from app.modules.notifications.service import flush_events
from app.modules.wiki.models import WikiPage

router = APIRouter(tags=["hubs"])

MAX = 200


class OutcomesIn(BaseModel):
    reveal_hex_ids: list[uuid.UUID] = Field(default_factory=list, max_length=MAX)
    discover_hub_ids: list[uuid.UUID] = Field(default_factory=list, max_length=MAX)
    lead_known_ids: list[uuid.UUID] = Field(default_factory=list, max_length=MAX)
    quest_status: dict[uuid.UUID, Literal["open", "completed", "failed"]] = Field(default_factory=dict)
    npcs_met: list[uuid.UUID] = Field(default_factory=list, max_length=MAX)  # wiki page ids


class OutcomeOut(BaseModel):
    id: uuid.UUID
    kind: str
    target_id: uuid.UUID
    label: str
    detail: str
    map_id: uuid.UUID | None = None  # hexes: where to show it
    created_at: datetime


def _record(db: Session, adv, user_id: uuid.UUID, kind: OutcomeKind, target: uuid.UUID, detail: str = "") -> None:
    exists = db.scalar(select(SessionOutcome.id).where(
        SessionOutcome.adventure_id == adv.id, SessionOutcome.kind == kind.value,
        SessionOutcome.target_id == target, SessionOutcome.detail == detail))
    if exists is None:
        db.add(SessionOutcome(adventure_id=adv.id, campaign_id=adv.campaign_id, kind=kind.value,
                              target_id=target, detail=detail, created_by_id=user_id))


def visible_outcomes(db: Session, m: Membership, adventure_id: uuid.UUID) -> list[OutcomeOut]:
    """The adventure's outcomes the viewer may see (callers check the adventure itself is visible)."""
    from app.modules.wiki.router import visible_filter

    rows = list(db.scalars(select(SessionOutcome).where(SessionOutcome.adventure_id == adventure_id)
                           .order_by(SessionOutcome.created_at)))
    ids = {o.target_id for o in rows}
    if not ids:
        return []
    hq = select(HexCell, HexMap).join(HexMap, HexMap.id == HexCell.map_id).where(HexCell.id.in_(ids))
    if not m.is_dm:
        hq = hq.where(HexCell.visibility == Visibility.revealed.value, HexMap.visible_to_players.is_(True))
    hexes = {c.id: (c.label or f"{mp.name} {c.q},{c.r}", mp.id) for c, mp in db.execute(hq)}
    hq2 = select(Hub).where(Hub.id.in_(ids))
    lq = select(Lead).where(Lead.id.in_(ids))
    if not m.is_dm:
        hq2 = hq2.where(Hub.discovered_at.is_not(None))
        lq = lq.where(Lead.known_at.is_not(None))
    hubs = {h.id: h.name for h in db.scalars(hq2)}
    leads = {x.id: x.title for x in db.scalars(lq)}
    pages = {p.id: p.title for p in db.scalars(select(WikiPage).where(WikiPage.id.in_(ids), visible_filter(m)))}
    out = []
    for o in rows:
        label, map_id = None, None
        if o.kind == OutcomeKind.hex_revealed.value and o.target_id in hexes:
            label, map_id = hexes[o.target_id]
        elif o.kind == OutcomeKind.hub_discovered.value:
            label = hubs.get(o.target_id)
        elif o.kind in (OutcomeKind.lead_known.value, OutcomeKind.quest_status.value):
            label = leads.get(o.target_id)
        elif o.kind == OutcomeKind.npc_met.value:
            label = pages.get(o.target_id)
        if label is not None:
            out.append(OutcomeOut(id=o.id, kind=o.kind, target_id=o.target_id, label=label, detail=o.detail,
                                  map_id=map_id, created_at=o.created_at))
    return out


def _manage(db: Session, adv_id: uuid.UUID, user):
    from app.modules.adventures.router import _manage as manage_adventure

    adv, m = manage_adventure(db, adv_id, user)
    if adv.status not in (AdventureStatus.open.value, AdventureStatus.completed.value):
        raise HTTPException(409, "Record what happened on an open or completed adventure")
    return adv, m


@router.get("/adventures/{adv_id}/outcomes", response_model=list[OutcomeOut])
def list_outcomes(adv_id: uuid.UUID, user: CurrentUser, db: DB) -> list[OutcomeOut]:
    from app.modules.adventures.router import _load

    adv, m = _load(db, adv_id, user)
    return visible_outcomes(db, m, adv.id)


@router.post("/adventures/{adv_id}/outcomes", response_model=list[OutcomeOut])
def record_outcomes(adv_id: uuid.UUID, body: OutcomesIn, user: CurrentUser, db: DB) -> list[OutcomeOut]:
    """Apply and record what this session changed. The adventure's DM may do this for any hub or
    lead the party touched, not only their own hubs: it's a record of play, not an edit of the hub."""
    adv, m = _manage(db, adv_id, user)
    cid = adv.campaign_id
    now = utcnow()

    cells = list(db.scalars(select(HexCell).join(HexMap, HexMap.id == HexCell.map_id).where(
        HexCell.id.in_(body.reveal_hex_ids), HexMap.campaign_id == cid))) if body.reveal_hex_ids else []
    if len(cells) != len(set(body.reveal_hex_ids)):
        raise HTTPException(422, "Unknown hex")
    changed_maps = set()
    for c in cells:
        if c.visibility == Visibility.dm_only.value:
            raise HTTPException(422, f"{c.label or 'That hex'} is DM-only; change it on the map first")
        if c.visibility != Visibility.revealed.value:
            c.visibility, c.revealed_at, c.revealed_by_id = Visibility.revealed.value, now, user.id
            changed_maps.add(c.map_id)
        _record(db, adv, user.id, OutcomeKind.hex_revealed, c.id)

    hubs = list(db.scalars(select(Hub).where(Hub.id.in_(body.discover_hub_ids), Hub.campaign_id == cid))) \
        if body.discover_hub_ids else []
    if len(hubs) != len(set(body.discover_hub_ids)):
        raise HTTPException(422, "Unknown hub")
    for h in hubs:
        if h.discovered_at is None:
            h.discovered_at, h.discovered_by_id = now, user.id
        _record(db, adv, user.id, OutcomeKind.hub_discovered, h.id)

    lead_ids = set(body.lead_known_ids) | set(body.quest_status)
    leads = {x.id: x for x in db.scalars(select(Lead).where(Lead.id.in_(lead_ids), Lead.campaign_id == cid))} \
        if lead_ids else {}
    if len(leads) != len(lead_ids):
        raise HTTPException(422, "Unknown quest or rumour")
    for lid in body.lead_known_ids:
        x = leads[lid]
        if x.known_at is None:
            x.known_at = now
        _record(db, adv, user.id, OutcomeKind.lead_known, x.id)
    for lid, st in body.quest_status.items():
        x = leads[lid]
        if x.kind != LeadKind.quest.value:
            raise HTTPException(422, "Only quests have a status")
        if x.known_at is None:
            x.known_at = now  # a quest the party moved is one they know about
        x.status = st
        _record(db, adv, user.id, OutcomeKind.quest_status, x.id, st)

    if body.npcs_met:
        found = set(db.scalars(select(WikiPage.id).where(WikiPage.id.in_(body.npcs_met),
                                                         WikiPage.campaign_id == cid)))
        if len(found) != len(set(body.npcs_met)):
            raise HTTPException(422, "Unknown wiki page")
        for pid in found:
            _record(db, adv, user.id, OutcomeKind.npc_met, pid)

    audit(db, "adventure.outcomes", actor_id=user.id, campaign_id=cid, target_type="adventure", target_id=adv.id,
          hexes=len(cells), hubs=len(hubs), leads=len(lead_ids), npcs=len(body.npcs_met))
    db.flush()
    announce_unlocked(db, cid)
    db.commit()
    flush_events(db)
    for map_id in changed_maps:
        publish(cid, "map.updated", map_id=map_id)
    publish(cid, "hubs.updated")
    publish(cid, "adventures.updated", adventure_id=adv.id)
    return visible_outcomes(db, m, adv.id)


@router.delete("/outcomes/{outcome_id}", status_code=204)
def delete_outcome(outcome_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    """Remove a record (e.g. a mistake). The change itself stays: re-fog or hide it where it lives."""
    o = db.get(SessionOutcome, outcome_id)
    if o is None:
        raise HTTPException(404, "Not found")
    _manage(db, o.adventure_id, user)
    db.delete(o)
    db.commit()
    publish(o.campaign_id, "adventures.updated", adventure_id=o.adventure_id)
    return Response(status_code=204)
