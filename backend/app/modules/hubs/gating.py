"""Who can see which adventure: hub discovery and prerequisites.

Rules, enforced on the server for every read path (web, Discord bot, alerts):
- DMs and admins see every adventure, with the reasons it is still hidden from players.
- Players never see drafts.
- Otherwise players see an adventure when its hub is discovered and all prerequisites are met,
  or when a DM has set gate_override, or when they already have a signup on it (they were there).
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.modules.adventures.models import Adventure, AdventureStatus, Signup
from app.modules.hubs.models import Hub, Lead, LeadKind, QuestStatus
from app.modules.maps.models import HexCell, HexMap, Visibility

PREREQ_KINDS = ("hex", "hub", "rumour", "quest", "quest_done")


@dataclass
class Prereq:
    kind: str
    id: uuid.UUID
    label: str
    met: bool


def _ids(advs: list[Adventure], kinds: tuple[str, ...]) -> set[uuid.UUID]:
    out = set()
    for a in advs:
        for p in a.prerequisites or []:
            if p.get("kind") in kinds:
                try:
                    out.add(uuid.UUID(str(p.get("id"))))
                except ValueError:
                    pass
    return out


def evaluate(db: Session, advs: list[Adventure]) -> dict[uuid.UUID, list[Prereq]]:
    """Every gate on each adventure (its hub first), with whether players have met it."""
    hub_ids = {a.hub_id for a in advs if a.hub_id} | _ids(advs, ("hub",))
    hubs = {h.id: h for h in db.scalars(select(Hub).where(Hub.id.in_(hub_ids)))} if hub_ids else {}
    hex_ids = _ids(advs, ("hex",))
    hexes = {h.id: h for h in db.scalars(select(HexCell).where(HexCell.id.in_(hex_ids)))} if hex_ids else {}
    lead_ids = _ids(advs, ("rumour", "quest", "quest_done"))
    leads = {x.id: x for x in db.scalars(select(Lead).where(Lead.id.in_(lead_ids)))} if lead_ids else {}

    out: dict[uuid.UUID, list[Prereq]] = {}
    for a in advs:
        gates: list[Prereq] = []
        if a.hub_id and (h := hubs.get(a.hub_id)):
            gates.append(Prereq("hub", h.id, h.name, h.discovered_at is not None))
        for p in a.prerequisites or []:
            kind = p.get("kind")
            try:
                pid = uuid.UUID(str(p.get("id")))
            except ValueError:
                continue
            if kind == "hub":
                h = hubs.get(pid)
                if h and pid != a.hub_id:
                    gates.append(Prereq("hub", pid, h.name, h.discovered_at is not None))
            elif kind == "hex":
                c = hexes.get(pid)
                if c:
                    label = c.label or f"hex {c.q},{c.r}"
                    gates.append(Prereq("hex", pid, label, c.visibility == Visibility.revealed.value))
            elif kind in ("rumour", "quest", "quest_done"):
                x = leads.get(pid)
                if x:
                    met = x.known_at is not None
                    if kind == "quest_done":
                        met = met and x.status == QuestStatus.completed.value
                    gates.append(Prereq(kind, pid, x.title, met))
            # A prerequisite whose target was deleted no longer gates anything.
        out[a.id] = gates
    return out


def unlocked(gates: list[Prereq]) -> bool:
    return all(g.met for g in gates)


def players_can_see(adv: Adventure, gates: list[Prereq]) -> bool:
    """Whether players in general see this adventure (ignores the viewer's own signups)."""
    if adv.status == AdventureStatus.draft.value:
        return False
    return adv.gate_override or unlocked(gates)


def visible_ids(db: Session, advs: list[Adventure], user_id: uuid.UUID, is_dm: bool) -> set[uuid.UUID]:
    if is_dm:
        return {a.id for a in advs}
    gates = evaluate(db, advs)
    seen = {a.id for a in advs if players_can_see(a, gates[a.id])}
    rest = [a.id for a in advs if a.id not in seen and a.status != AdventureStatus.draft.value]
    if rest:
        seen |= set(db.scalars(select(Signup.adventure_id).where(
            Signup.adventure_id.in_(rest), Signup.user_id == user_id)))
    return seen


def validate_prereqs(db: Session, campaign_id: uuid.UUID, prereqs: list[dict]) -> list[dict]:
    """Check each prerequisite names something in this campaign; return them normalised."""
    from fastapi import HTTPException

    out, seen = [], set()
    for p in prereqs:
        kind, pid = p["kind"], uuid.UUID(str(p["id"]))
        if (kind, pid) in seen:
            continue
        seen.add((kind, pid))
        if kind == "hub":
            ok = db.scalar(select(Hub.id).where(Hub.id == pid, Hub.campaign_id == campaign_id))
        elif kind == "hex":
            ok = db.scalar(select(HexCell.id).join(HexMap, HexMap.id == HexCell.map_id)
                           .where(HexCell.id == pid, HexMap.campaign_id == campaign_id))
        else:
            want = LeadKind.rumour.value if kind == "rumour" else LeadKind.quest.value
            ok = db.scalar(select(Lead.id).where(Lead.id == pid, Lead.campaign_id == campaign_id,
                                                 Lead.kind == want))
        if ok is None:
            raise HTTPException(422, f"Unknown {kind.replace('_done', '')} in prerequisites")
        out.append({"kind": kind, "id": str(pid)})
    return out


def auto_discover(db: Session, campaign_id: uuid.UUID | None = None) -> list[Hub]:
    """Discover hubs whose hex has been revealed on the map."""
    stmt = select(Hub).join(HexCell, HexCell.id == Hub.hex_id).where(
        Hub.discovered_at.is_(None), Hub.discover_with_hex.is_(True),
        HexCell.visibility == Visibility.revealed.value,
    )
    if campaign_id is not None:
        stmt = stmt.where(Hub.campaign_id == campaign_id)
    rows = list(db.scalars(stmt.with_for_update(of=Hub, skip_locked=True)))
    now = utcnow()
    for h in rows:
        h.discovered_at = now
    return rows


def announce_unlocked(db: Session, campaign_id: uuid.UUID | None = None) -> list[Adventure]:
    """Announce open adventures that players can now see but were never told about."""
    from app.modules.adventures.service import announce_open

    auto_discover(db, campaign_id)
    stmt = select(Adventure).where(
        Adventure.status == AdventureStatus.open.value, Adventure.announced_at.is_(None))
    if campaign_id is not None:
        stmt = stmt.where(Adventure.campaign_id == campaign_id)
    waiting = list(db.scalars(stmt))
    gates = evaluate(db, waiting)
    ready = [a.id for a in waiting if players_can_see(a, gates[a.id])]
    if not ready:
        return []
    # Lock only the ones about to change, so routine reads don't hold row locks.
    done = list(db.scalars(select(Adventure).where(
        Adventure.id.in_(ready), Adventure.announced_at.is_(None)).with_for_update(skip_locked=True)))
    for a in done:
        announce_open(db, a)
    return done
