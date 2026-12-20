import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.factions.models import Faction, ReputationEntry


def rank_of(f: Faction, score: int) -> dict:
    ranks = sorted(f.ranks or [], key=lambda r: r["min"])
    if not ranks:
        return {"name": "", "min": 0, "price_percent": 100}
    best = ranks[0]
    for r in ranks:
        if score >= r["min"]:
            best = r
    return best


def scores(db: Session, faction_ids: list[uuid.UUID], character_ids: list[uuid.UUID]) -> dict[tuple, int]:
    """(faction_id, character_id) -> standing (0 when nothing recorded)."""
    if not faction_ids or not character_ids:
        return {}
    rows = db.execute(select(ReputationEntry.faction_id, ReputationEntry.character_id, func.sum(ReputationEntry.amount))
                      .where(ReputationEntry.faction_id.in_(faction_ids), ReputationEntry.character_id.in_(character_ids))
                      .group_by(ReputationEntry.faction_id, ReputationEntry.character_id))
    return {(f, c): int(n) for f, c, n in rows}


def standing(db: Session, faction_id: uuid.UUID, character_id: uuid.UUID) -> int:
    return scores(db, [faction_id], [character_id]).get((faction_id, character_id), 0)


def unmet_requirements(db: Session, reqs: list[dict], character_id: uuid.UUID) -> list[str]:
    """Why a character can't join an adventure with these reputation requirements ([] = fine)."""
    out = []
    for r in reqs or []:
        f = db.get(Faction, uuid.UUID(str(r["faction_id"])))
        if f is None:
            continue  # faction deleted: no longer a requirement
        if standing(db, f.id, character_id) < int(r["min"]):
            need = next((x["name"] for x in sorted(f.ranks or [], key=lambda x: x["min"]) if x["min"] == int(r["min"])), None)
            out.append(f"{need or 'standing ' + str(r['min'])} with {f.name}" if f.visible
                       else "the favour of someone you haven't met")
    return out


def price_percent(db: Session, faction_id: uuid.UUID | None, character_id: uuid.UUID) -> int:
    if faction_id is None:
        return 100
    f = db.get(Faction, faction_id)
    return int(rank_of(f, standing(db, f.id, character_id)).get("price_percent", 100)) if f else 100


def validate_reqs(db: Session, campaign_id: uuid.UUID, reqs: list[dict]) -> list[dict]:
    from fastapi import HTTPException

    out, seen = [], set()
    for r in reqs:
        fid = uuid.UUID(str(r["faction_id"]))
        if fid in seen:
            continue
        seen.add(fid)
        if db.scalar(select(Faction.id).where(Faction.id == fid, Faction.campaign_id == campaign_id)) is None:
            raise HTTPException(422, "Unknown faction in the reputation requirements")
        out.append({"faction_id": str(fid), "min": int(r["min"])})
    return out


def rep_out(db: Session, reqs: list[dict], is_dm: bool) -> list[dict]:
    out = []
    for r in reqs or []:
        f = db.get(Faction, uuid.UUID(str(r["faction_id"])))
        if f is None:
            continue
        rank = next((x["name"] for x in f.ranks or [] if x["min"] == int(r["min"])), f"standing {r['min']}")
        label = f"{rank} with {f.name}" if (f.visible or is_dm) else "the favour of someone you haven't met"
        out.append({"faction_id": f.id, "min": int(r["min"]), "label": label})
    return out
