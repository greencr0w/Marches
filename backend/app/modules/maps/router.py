import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import or_, select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, Membership, get_membership, require
from app.core.events import publish
from app.modules.campaigns.models import Role
from app.modules.maps.hexgrid import in_bounds
from app.modules.maps.models import HexCell, HexMap, MapMarker, TileDefinition, Visibility
from app.modules.maps.schemas import (
    CellBatchIn,
    CellIn,
    CellOut,
    MapIn,
    MapPatch,
    MapSummary,
    MapView,
    MarkerIn,
    MarkerOut,
    MarkerPatch,
    RevealIn,
    TileIn,
    TileOut,
    TilePatch,
)
from app.modules.media.models import MediaFile

router = APIRouter(tags=["maps"])


def _load_map(db: Session, map_id: uuid.UUID, user) -> tuple[HexMap, Membership]:
    m = db.get(HexMap, map_id)
    if m is None:
        raise HTTPException(404, "Map not found")
    mem = get_membership(db, m.campaign_id, user)
    if not m.visible_to_players and not mem.is_dm:
        raise HTTPException(404, "Map not found")
    return m, mem


def _check_bounds(hm: HexMap, q: int, r: int) -> None:
    if not in_bounds(q, r, hm.orientation, hm.cols, hm.rows):
        raise HTTPException(422, "That hex is outside the map; enlarge the map first")


def _cell_out(c: HexCell, dm: bool) -> CellOut:
    return CellOut(
        id=c.id, q=c.q, r=c.r, tile_id=c.tile_id, rotation=c.rotation, visibility=c.visibility,
        label=c.label, dm_notes=c.dm_notes if dm else None, revealed_at=c.revealed_at,
    )


# ---- maps -----------------------------------------------------------------


@router.get("/campaigns/{campaign_id}/maps", response_model=list[MapSummary])
def list_maps(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> list[HexMap]:
    m = get_membership(db, campaign_id, user)
    q = select(HexMap).where(HexMap.campaign_id == campaign_id)
    if not m.is_dm:
        q = q.where(HexMap.visible_to_players.is_(True))
    return list(db.scalars(q.order_by(HexMap.created_at)))


@router.post("/campaigns/{campaign_id}/maps", response_model=MapSummary, status_code=201)
def create_map(campaign_id: uuid.UUID, body: MapIn, user: CurrentUser, db: DB) -> HexMap:
    require(get_membership(db, campaign_id, user), Role.dm)
    hm = HexMap(campaign_id=campaign_id, **body.model_dump())
    db.add(hm)
    db.flush()
    audit(db, "map.create", actor_id=user.id, campaign_id=campaign_id, target_type="map", target_id=hm.id)
    db.commit()
    return hm


@router.patch("/maps/{map_id}", response_model=MapSummary)
def update_map(map_id: uuid.UUID, body: MapPatch, user: CurrentUser, db: DB) -> HexMap:
    hm, m = _load_map(db, map_id, user)
    require(m, Role.dm)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(hm, k, v)
    audit(db, "map.update", actor_id=user.id, campaign_id=hm.campaign_id, target_type="map", target_id=hm.id,
          **changes)
    db.commit()
    publish(hm.campaign_id, "map.updated", map_id=hm.id)
    return hm


@router.get("/maps/{map_id}", response_model=MapView)
def get_map(map_id: uuid.UUID, user: CurrentUser, db: DB, as_player: bool = False) -> MapView:
    """DMs get every cell and marker. Players (or a DM previewing with as_player) get only what
    has been revealed, and never DM notes."""
    hm, m = _load_map(db, map_id, user)
    dm = m.is_dm and not as_player
    cq = select(HexCell).where(HexCell.map_id == map_id)
    mq = select(MapMarker).where(MapMarker.map_id == map_id)
    if not dm:
        cq = cq.where(HexCell.visibility == Visibility.revealed.value)
        mq = mq.where(MapMarker.visibility == Visibility.revealed.value)
    cells = list(db.scalars(cq))
    markers = list(db.scalars(mq))
    if not dm:
        # A revealed marker on a hex players can't see would give the hex away.
        seen = {(c.q, c.r) for c in cells}
        markers = [mk for mk in markers if (mk.q, mk.r) in seen]
    return MapView(
        map=MapSummary.model_validate(hm),
        is_dm_view=dm,
        cells=[_cell_out(c, dm) for c in cells],
        markers=[MarkerOut.model_validate(mk) for mk in markers],
    )


# ---- cells ----------------------------------------------------------------


def _validate_tile(db: Session, tile_id: uuid.UUID | None, campaign_id: uuid.UUID) -> None:
    if tile_id is None:
        return
    t = db.get(TileDefinition, tile_id)
    if t is None or t.campaign_id not in (None, campaign_id):
        raise HTTPException(422, "Unknown tile")


@router.put("/maps/{map_id}/cells/{q}/{r}", response_model=CellOut)
def put_cell(map_id: uuid.UUID, q: int, r: int, body: CellIn, user: CurrentUser, db: DB) -> CellOut:
    hm, m = _load_map(db, map_id, user)
    require(m, Role.dm)
    _check_bounds(hm, q, r)
    _validate_tile(db, body.tile_id, hm.campaign_id)

    for attempt in range(2):  # a concurrent insert of the same hex loses the race once, then updates
        cell = db.scalar(select(HexCell).where(HexCell.map_id == map_id, HexCell.q == q, HexCell.r == r))
        created = cell is None
        if created:
            cell = HexCell(map_id=map_id, q=q, r=r)
            db.add(cell)
        was_revealed = cell.visibility == Visibility.revealed.value
        for k, v in body.model_dump().items():
            setattr(cell, k, v)
        if body.visibility == Visibility.revealed.value and not was_revealed:
            cell.revealed_at, cell.revealed_by_id = utcnow(), user.id
        try:
            db.flush()
            break
        except IntegrityError:
            db.rollback()
            if attempt:
                raise
    audit(db, "map.cell.place" if created else "map.cell.update", actor_id=user.id, campaign_id=hm.campaign_id,
          target_type="hex", target_id=cell.id, q=q, r=r, tile_id=body.tile_id, visibility=body.visibility)
    db.commit()
    publish(hm.campaign_id, "map.updated", map_id=map_id)
    return _cell_out(cell, True)


@router.post("/maps/{map_id}/cells/batch", response_model=list[CellOut])
def batch_cells(map_id: uuid.UUID, body: CellBatchIn, user: CurrentUser, db: DB) -> list[CellOut]:
    """Place, change or clear many hexes in one request and one live update (strokes, fills, undo)."""
    hm, m = _load_map(db, map_id, user)
    require(m, Role.dm)
    wanted = {(c.q, c.r): c for c in body.set}
    clear = {(c.q, c.r) for c in body.clear} - set(wanted)
    for q, r in [*wanted, *clear]:
        _check_bounds(hm, q, r)
    for tile_id in {c.tile_id for c in body.set if c.tile_id}:
        _validate_tile(db, tile_id, hm.campaign_id)
    coords = [*wanted, *clear]
    if not coords:
        return []
    # Lock the map so two DMs' strokes over the same hexes apply one after the other.
    db.refresh(hm, with_for_update=True)
    existing = {(c.q, c.r): c for c in db.scalars(select(HexCell).where(
        HexCell.map_id == map_id, tuple_(HexCell.q, HexCell.r).in_(coords)))}
    now = utcnow()
    out = []
    for (q, r), body_cell in wanted.items():
        cell = existing.get((q, r))
        if cell is None:
            cell = HexCell(map_id=map_id, q=q, r=r)
            db.add(cell)
        was_revealed = cell.visibility == Visibility.revealed.value
        for k, v in body_cell.model_dump(exclude={"q", "r"}).items():
            setattr(cell, k, v)
        if cell.visibility == Visibility.revealed.value and not was_revealed:
            cell.revealed_at, cell.revealed_by_id = now, user.id
        out.append(cell)
    for qr in clear:
        if (cell := existing.get(qr)) is not None:
            db.delete(cell)
    db.flush()
    audit(db, "map.cells.batch", actor_id=user.id, campaign_id=hm.campaign_id, target_type="map", target_id=map_id,
          set=len(wanted), cleared=len(clear))
    db.commit()
    publish(hm.campaign_id, "map.updated", map_id=map_id)
    return [_cell_out(c, True) for c in out]


@router.delete("/maps/{map_id}/cells/{q}/{r}", status_code=204)
def delete_cell(map_id: uuid.UUID, q: int, r: int, user: CurrentUser, db: DB) -> None:
    hm, m = _load_map(db, map_id, user)
    require(m, Role.dm)
    cell = db.scalar(select(HexCell).where(HexCell.map_id == map_id, HexCell.q == q, HexCell.r == r))
    if cell is None:
        raise HTTPException(404, "No tile on that hex")
    db.delete(cell)
    audit(db, "map.cell.clear", actor_id=user.id, campaign_id=hm.campaign_id, target_type="hex",
          target_id=cell.id, q=q, r=r)
    db.commit()
    publish(hm.campaign_id, "map.updated", map_id=map_id)


@router.post("/maps/{map_id}/reveal", response_model=list[CellOut])
def reveal_cells(map_id: uuid.UUID, body: RevealIn, user: CurrentUser, db: DB) -> list[CellOut]:
    """Reveal (or re-fog) placed hexes in bulk, e.g. after a session. DM-only hexes are skipped."""
    hm, m = _load_map(db, map_id, user)
    require(m, Role.dm)
    wanted = {(c.q, c.r) for c in body.cells}
    cond = or_(*[(HexCell.q == q) & (HexCell.r == r) for q, r in wanted])
    cells = list(db.scalars(select(HexCell).where(HexCell.map_id == map_id, cond)))
    changed = []
    now = utcnow()
    for c in cells:
        if c.visibility == Visibility.dm_only.value:
            continue
        target = Visibility.revealed.value if body.reveal else Visibility.unknown.value
        if c.visibility != target:
            c.visibility = target
            if body.reveal:
                c.revealed_at, c.revealed_by_id = now, user.id
            changed.append(c)
    if changed:
        audit(db, "map.reveal" if body.reveal else "map.fog", actor_id=user.id, campaign_id=hm.campaign_id,
              target_type="map", target_id=map_id, cells=[[c.q, c.r] for c in changed])
        db.commit()
        publish(hm.campaign_id, "map.updated", map_id=map_id)
    return [_cell_out(c, True) for c in changed]


# ---- markers --------------------------------------------------------------


@router.post("/maps/{map_id}/markers", response_model=MarkerOut, status_code=201)
def create_marker(map_id: uuid.UUID, body: MarkerIn, user: CurrentUser, db: DB) -> MapMarker:
    hm, m = _load_map(db, map_id, user)
    require(m, Role.dm)
    _check_bounds(hm, body.q, body.r)
    mk = MapMarker(map_id=map_id, **body.model_dump())
    db.add(mk)
    db.flush()
    audit(db, "map.marker.create", actor_id=user.id, campaign_id=hm.campaign_id, target_type="marker",
          target_id=mk.id)
    db.commit()
    publish(hm.campaign_id, "map.updated", map_id=map_id)
    return mk


def _load_marker(db: Session, marker_id: uuid.UUID, user) -> tuple[MapMarker, HexMap]:
    mk = db.get(MapMarker, marker_id)
    if mk is None:
        raise HTTPException(404, "Marker not found")
    hm, m = _load_map(db, mk.map_id, user)
    require(m, Role.dm)
    return mk, hm


@router.patch("/markers/{marker_id}", response_model=MarkerOut)
def update_marker(marker_id: uuid.UUID, body: MarkerPatch, user: CurrentUser, db: DB) -> MapMarker:
    mk, hm = _load_marker(db, marker_id, user)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(mk, k, v)
    audit(db, "map.marker.update", actor_id=user.id, campaign_id=hm.campaign_id, target_type="marker",
          target_id=mk.id, fields=sorted(changes))
    db.commit()
    publish(hm.campaign_id, "map.updated", map_id=hm.id)
    return mk


@router.delete("/markers/{marker_id}", status_code=204)
def delete_marker(marker_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    mk, hm = _load_marker(db, marker_id, user)
    db.delete(mk)
    audit(db, "map.marker.delete", actor_id=user.id, campaign_id=hm.campaign_id, target_type="marker",
          target_id=mk.id)
    db.commit()
    publish(hm.campaign_id, "map.updated", map_id=hm.id)


# ---- tile library ---------------------------------------------------------


@router.get("/campaigns/{campaign_id}/tiles", response_model=list[TileOut])
def list_tiles(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> list[TileDefinition]:
    m = get_membership(db, campaign_id, user)
    q = select(TileDefinition).where(
        or_(TileDefinition.campaign_id.is_(None), TileDefinition.campaign_id == campaign_id)
    )
    if not m.is_dm:
        q = q.where(or_(TileDefinition.dm_only.is_(False), TileDefinition.id.in_(revealed_tile_ids(campaign_id))))
    return list(db.scalars(q.order_by(TileDefinition.category, TileDefinition.name)))


def revealed_tile_ids(campaign_id: uuid.UUID):
    """Tiles on a hex players can see, on a map they can see."""
    return (
        select(HexCell.tile_id).join(HexMap, HexMap.id == HexCell.map_id)
        .where(HexMap.campaign_id == campaign_id, HexMap.visible_to_players.is_(True),
               HexCell.visibility == Visibility.revealed.value, HexCell.tile_id.is_not(None))
    )


@router.patch("/tiles/{tile_id}", response_model=TileOut)
def update_tile(tile_id: uuid.UUID, body: TilePatch, user: CurrentUser, db: DB) -> TileDefinition:
    t = db.get(TileDefinition, tile_id)
    if t is None or t.campaign_id is None:
        raise HTTPException(404, "Tile not found (built-in tiles can't be changed)")
    require(get_membership(db, t.campaign_id, user), Role.dm)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(t, k, v)
    audit(db, "tile.update", actor_id=user.id, campaign_id=t.campaign_id, target_type="tile", target_id=t.id,
          fields=sorted(changes))
    db.commit()
    publish(t.campaign_id, "map.updated")
    return t


@router.post("/campaigns/{campaign_id}/tiles", response_model=TileOut, status_code=201)
def create_tile(campaign_id: uuid.UUID, body: TileIn, user: CurrentUser, db: DB) -> TileDefinition:
    require(get_membership(db, campaign_id, user), Role.dm)
    if body.image_id is not None:
        img = db.get(MediaFile, body.image_id)
        if img is None or img.campaign_id != campaign_id or img.kind != "tile":
            raise HTTPException(422, "Unknown tile image")
    if db.scalar(select(TileDefinition).filter_by(campaign_id=campaign_id, key=body.key)):
        raise HTTPException(409, "A tile with that key already exists")
    t = TileDefinition(campaign_id=campaign_id, **body.model_dump())
    db.add(t)
    db.flush()
    audit(db, "tile.create", actor_id=user.id, campaign_id=campaign_id, target_type="tile", target_id=t.id)
    db.commit()
    return t


@router.delete("/tiles/{tile_id}", status_code=204)
def delete_tile(tile_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    t = db.get(TileDefinition, tile_id)
    if t is None or t.campaign_id is None:
        raise HTTPException(404, "Tile not found (built-in tiles can't be deleted)")
    require(get_membership(db, t.campaign_id, user), Role.dm)
    db.delete(t)
    audit(db, "tile.delete", actor_id=user.id, campaign_id=t.campaign_id, target_type="tile", target_id=t.id)
    db.commit()
    publish(t.campaign_id, "map.updated")
