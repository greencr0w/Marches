"""Player cartography: routes and suspected sites that players draw and DMs review.

Fog of war rules, all enforced here rather than in the browser:
- players may only draw on hexes that are revealed to them right now;
- a player sees accepted sketches plus their own, never other players' drafts or pending ones;
- everything a player receives is clipped to hexes that are revealed *now*, so a route drawn
  before a DM re-fogged part of the map can't give the fogged hexes away;
- review notes go to the author and DMs only.
"""

import uuid
from itertools import pairwise

from fastapi import APIRouter, HTTPException
from sqlalchemy import or_, select, tuple_
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, Membership
from app.core.events import publish
from app.modules.maps.hexgrid import distance
from app.modules.maps.models import HexCell, HexMap, MapMarker, MapSketch, SketchStatus, Visibility
from app.modules.maps.router import _check_bounds, _load_map
from app.modules.maps.schemas import SketchIn, SketchOut, SketchPatch, SketchReview
from app.modules.notifications.service import flush_events, notify
from app.modules.users.models import User

router = APIRouter(tags=["maps"])

Point = tuple[int, int]


def _revealed(db: Session, map_id: uuid.UUID, points: list[Point] | None = None) -> set[Point]:
    q = select(HexCell.q, HexCell.r).where(HexCell.map_id == map_id, HexCell.visibility == Visibility.revealed.value)
    if points is not None:
        if not points:
            return set()
        q = q.where(tuple_(HexCell.q, HexCell.r).in_(list(set(points))))
    return {(q_, r_) for q_, r_ in db.execute(q)}


def _validate_points(db: Session, hm: HexMap, mem: Membership, kind: str, raw: list) -> list[Point]:
    points = [(int(q), int(r)) for q, r in raw]
    if kind == "site" and len(points) != 1:
        raise HTTPException(422, "A suspected site is a single hex")
    if kind == "route":
        if len(points) < 2:
            raise HTTPException(422, "A route needs at least two hexes")
        if any(distance(a, b) != 1 for a, b in pairwise(points)):
            raise HTTPException(422, "Each hex of a route must touch the one before it")
    for q, r in points:
        _check_bounds(hm, q, r)
    if not mem.is_dm:
        seen = _revealed(db, hm.id, points)
        if any(p not in seen for p in points):
            # Same answer whether the hex is fogged, DM-only or empty: nothing to learn here.
            raise HTTPException(422, "You can only draw on hexes your party has explored")
    return points


def _out(s: MapSketch, user: User, dm: bool, names: dict, seen: set[Point] | None) -> SketchOut | None:
    points = [tuple(p) for p in s.points]
    if seen is not None:
        points = [p for p in points if p in seen]
        if not points:
            return None
    mine = s.author_id == user.id
    return SketchOut(
        id=s.id, map_id=s.map_id, kind=s.kind, label=s.label, note=s.note, points=points, status=s.status,
        author_id=s.author_id, author_name=names.get(s.author_id, "a former member"), mine=mine,
        review_note=s.review_note if (dm or mine) else "", reviewed_at=s.reviewed_at, created_at=s.created_at,
    )


def _names(db: Session, sketches: list[MapSketch]) -> dict:
    ids = {s.author_id for s in sketches if s.author_id}
    if not ids:
        return {}
    return dict(db.execute(select(User.id, User.display_name).where(User.id.in_(ids))).all())


def _one(db: Session, s: MapSketch, user: User, mem: Membership) -> SketchOut:
    seen = None if mem.is_dm else _revealed(db, s.map_id)
    out = _out(s, user, mem.is_dm, _names(db, [s]), seen)
    if out is None:  # the author's own sketch, entirely re-fogged since
        raise HTTPException(404, "Sketch not found")
    return out


def _load(db: Session, sketch_id: uuid.UUID, user: User) -> tuple[MapSketch, HexMap, Membership]:
    s = db.get(MapSketch, sketch_id)
    if s is None:
        raise HTTPException(404, "Sketch not found")
    hm, mem = _load_map(db, s.map_id, user)
    visible = s.author_id == user.id or (
        s.status == SketchStatus.accepted.value or (mem.is_dm and s.status != SketchStatus.draft.value)
    )
    if not visible:
        raise HTTPException(404, "Sketch not found")
    return s, hm, mem


@router.get("/maps/{map_id}/sketches", response_model=list[SketchOut])
def list_sketches(map_id: uuid.UUID, user: CurrentUser, db: DB, as_player: bool = False) -> list[SketchOut]:
    _, mem = _load_map(db, map_id, user)
    dm = mem.is_dm and not as_player
    q = select(MapSketch).where(MapSketch.map_id == map_id)
    if dm:
        q = q.where(or_(MapSketch.status != SketchStatus.draft.value, MapSketch.author_id == user.id))
    elif as_player:
        q = q.where(MapSketch.status == SketchStatus.accepted.value)
    else:
        q = q.where(or_(MapSketch.status == SketchStatus.accepted.value, MapSketch.author_id == user.id))
    sketches = list(db.scalars(q.order_by(MapSketch.created_at)))
    seen = None if dm else _revealed(db, map_id)
    names = _names(db, sketches)
    out = [_out(s, user, dm, names, seen) for s in sketches]
    return [o for o in out if o is not None]


@router.post("/maps/{map_id}/sketches", response_model=SketchOut, status_code=201)
def create_sketch(map_id: uuid.UUID, body: SketchIn, user: CurrentUser, db: DB) -> SketchOut:
    hm, mem = _load_map(db, map_id, user)
    points = _validate_points(db, hm, mem, body.kind, body.points)
    s = MapSketch(
        map_id=map_id, author_id=user.id, kind=body.kind, label=body.label, note=body.note, points=points,
        status=SketchStatus.submitted.value if body.submit else SketchStatus.draft.value,
    )
    db.add(s)
    db.flush()
    audit(db, "map.sketch.create", actor_id=user.id, campaign_id=hm.campaign_id, target_type="sketch",
          target_id=s.id, kind=body.kind, status=s.status)
    db.commit()
    if body.submit:
        publish(hm.campaign_id, "map.updated", map_id=map_id)
    return _one(db, s, user, mem)


@router.patch("/sketches/{sketch_id}", response_model=SketchOut)
def update_sketch(sketch_id: uuid.UUID, body: SketchPatch, user: CurrentUser, db: DB) -> SketchOut:
    """Authors change their own drafts, and rejected sketches (which go back to being drafts)."""
    s, hm, mem = _load(db, sketch_id, user)
    if s.author_id != user.id:
        raise HTTPException(403, "Only the author can change a sketch")
    if s.status not in (SketchStatus.draft.value, SketchStatus.rejected.value):
        raise HTTPException(409, "Withdraw it from review before changing it")
    changes = body.model_dump(exclude_unset=True)
    if "points" in changes:
        changes["points"] = _validate_points(db, hm, mem, s.kind, changes["points"])
    for k, v in changes.items():
        setattr(s, k, v)
    s.status = SketchStatus.draft.value
    audit(db, "map.sketch.update", actor_id=user.id, campaign_id=hm.campaign_id, target_type="sketch",
          target_id=s.id, fields=sorted(changes))
    db.commit()
    return _one(db, s, user, mem)


@router.post("/sketches/{sketch_id}/submit", response_model=SketchOut)
def submit_sketch(sketch_id: uuid.UUID, user: CurrentUser, db: DB, withdraw: bool = False) -> SketchOut:
    s, hm, mem = _load(db, sketch_id, user)
    if s.author_id != user.id:
        raise HTTPException(403, "Only the author can submit a sketch")
    if withdraw:
        if s.status != SketchStatus.submitted.value:
            raise HTTPException(409, "It isn't waiting for review")
        s.status = SketchStatus.draft.value
    else:
        if s.status not in (SketchStatus.draft.value, SketchStatus.rejected.value):
            raise HTTPException(409, "It has already been sent for review")
        # Re-check: the DM may have fogged some of it again since it was drawn.
        s.points = _validate_points(db, hm, mem, s.kind, s.points)
        s.status = SketchStatus.submitted.value
    audit(db, "map.sketch.withdraw" if withdraw else "map.sketch.submit", actor_id=user.id,
          campaign_id=hm.campaign_id, target_type="sketch", target_id=s.id)
    db.commit()
    publish(hm.campaign_id, "map.updated", map_id=hm.id)
    return _one(db, s, user, mem)


@router.post("/sketches/{sketch_id}/review", response_model=SketchOut)
def review_sketch(sketch_id: uuid.UUID, body: SketchReview, user: CurrentUser, db: DB) -> SketchOut:
    """DMs accept (shown to every player as player cartography) or send back with a note.
    An accepted sketch can be rejected later, e.g. once the party learns the rumour was false."""
    s, hm, mem = _load(db, sketch_id, user)
    if not mem.is_dm:
        raise HTTPException(403, "Only DMs review player maps")
    if s.status == SketchStatus.draft.value:
        raise HTTPException(409, "The author hasn't submitted it")
    if body.make_marker and (not body.accept or s.kind != "site"):
        raise HTTPException(422, "Only an accepted site can become a marker")
    s.status = SketchStatus.accepted.value if body.accept else SketchStatus.rejected.value
    s.review_note = body.note
    s.reviewed_by_id, s.reviewed_at = user.id, utcnow()
    marker = None
    if body.make_marker:
        (q, r), = s.points
        marker = MapMarker(map_id=hm.id, q=q, r=r, kind=body.make_marker, label=s.label, description=s.note,
                           visibility=Visibility.revealed.value)
        db.add(marker)
        db.flush()
    audit(db, "map.sketch.accept" if body.accept else "map.sketch.reject", actor_id=user.id,
          campaign_id=hm.campaign_id, target_type="sketch", target_id=s.id,
          marker_id=marker.id if marker else None)
    if s.author_id and s.author_id != user.id:
        verb = "added to the map" if body.accept else "sent back"
        notify(db, s.author_id, hm.campaign_id, "map.sketch", f"Your {s.kind} “{s.label}” was {verb}",
               link=f"/c/{hm.campaign_id}/map?map={hm.id}", sketch_id=s.id)
    db.commit()
    flush_events(db)
    publish(hm.campaign_id, "map.updated", map_id=hm.id)
    return _one(db, s, user, mem)


@router.delete("/sketches/{sketch_id}", status_code=204)
def delete_sketch(sketch_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    s, hm, mem = _load(db, sketch_id, user)
    if s.author_id != user.id and not mem.is_dm:
        raise HTTPException(403, "Only the author or a DM can remove a sketch")
    was_public = s.status != SketchStatus.draft.value
    db.delete(s)
    audit(db, "map.sketch.delete", actor_id=user.id, campaign_id=hm.campaign_id, target_type="sketch",
          target_id=s.id)
    db.commit()
    if was_public:
        publish(hm.campaign_id, "map.updated", map_id=hm.id)
