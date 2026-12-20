import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import and_, or_, select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, Membership, get_membership, require
from app.core.events import publish
from app.modules.campaigns.models import Role
from app.modules.characters.models import Character
from app.modules.journals.models import EntryKind, EntryStatus, JournalEntry
from app.modules.maps.hexgrid import in_bounds
from app.modules.maps.models import HexCell, HexMap, MapMarker, MarkerKnowledge, TileDefinition, Visibility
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
    MarkerPlace,
    RevealIn,
    TileIn,
    TileOut,
    TilePatch,
)
from app.modules.maps.symbols import SYMBOL_KIND
from app.modules.media.models import MediaFile
from app.modules.media.router import image_size
from app.modules.wiki.knowledge import known_by, known_to_me, set_known, tell

router = APIRouter(tags=["maps"])


def _load_map(db: Session, map_id: uuid.UUID, user) -> tuple[HexMap, Membership]:
    m = db.get(HexMap, map_id)
    if m is None:
        raise HTTPException(404, "Map not found")
    mem = get_membership(db, m.campaign_id, user)
    if not m.visible_to_players and not mem.is_dm:
        raise HTTPException(404, "Map not found")
    return m, mem


def _require_hex(hm: HexMap) -> None:
    if hm.kind != "hex":
        raise HTTPException(422, "This is a picture map: it has pins, not hexes")


def _check_bounds(hm: HexMap, q: int, r: int) -> None:
    _require_hex(hm)
    if not in_bounds(q, r, hm.orientation, hm.cols, hm.rows):
        raise HTTPException(422, "That hex is outside the map; enlarge the map first")


def _cell_out(c: HexCell, dm: bool) -> CellOut:
    return CellOut(
        id=c.id, q=c.q, r=c.r, tile_id=c.tile_id, rotation=c.rotation, visibility=c.visibility,
        label=c.label, dm_notes=c.dm_notes if dm else None, revealed_at=c.revealed_at,
    )


# ---- maps -----------------------------------------------------------------


def _summaries(db: Session, maps: list[HexMap], dm: bool) -> list[MapSummary]:
    """Players only learn which hex a close-up belongs to once that hex is revealed to them."""
    out = [MapSummary.model_validate(hm) for hm in maps]
    if dm:
        return out
    linked = [s for s in out if s.parent_map_id]
    if linked:
        wanted = {(s.parent_map_id, s.parent_q, s.parent_r) for s in linked}
        seen = set(db.execute(
            select(HexCell.map_id, HexCell.q, HexCell.r).join(HexMap, HexMap.id == HexCell.map_id).where(
                HexMap.visible_to_players.is_(True), HexCell.visibility == Visibility.revealed.value,
                tuple_(HexCell.map_id, HexCell.q, HexCell.r).in_(list(wanted)))).all())
        for s in linked:
            if (s.parent_map_id, s.parent_q, s.parent_r) not in seen:
                s.parent_map_id = s.parent_q = s.parent_r = None
    return out


def _validate_map_links(db: Session, hm: HexMap) -> None:
    if hm.kind == "image":
        img = db.get(MediaFile, hm.image_id) if hm.image_id else None
        if img is None or img.campaign_id != hm.campaign_id or img.kind != "map":
            raise HTTPException(422, "A picture map needs an uploaded map picture")
        hm.image_width, hm.image_height = image_size(img)
    elif hm.image_id is not None:
        raise HTTPException(422, "Only picture maps have a picture")
    parent = (hm.parent_map_id, hm.parent_q, hm.parent_r)
    if any(v is not None for v in parent):
        if any(v is None for v in parent):
            raise HTTPException(422, "Linking to a hex needs the map and both coordinates")
        pm = db.get(HexMap, hm.parent_map_id)
        if pm is None or pm.campaign_id != hm.campaign_id or pm.id == hm.id:
            raise HTTPException(422, "Unknown parent map")
        _check_bounds(pm, hm.parent_q, hm.parent_r)


@router.get("/campaigns/{campaign_id}/maps", response_model=list[MapSummary])
def list_maps(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> list[MapSummary]:
    m = get_membership(db, campaign_id, user)
    q = select(HexMap).where(HexMap.campaign_id == campaign_id)
    if not m.is_dm:
        q = q.where(HexMap.visible_to_players.is_(True))
    return _summaries(db, list(db.scalars(q.order_by(HexMap.created_at))), m.is_dm)


@router.post("/campaigns/{campaign_id}/maps", response_model=MapSummary, status_code=201)
def create_map(campaign_id: uuid.UUID, body: MapIn, user: CurrentUser, db: DB) -> HexMap:
    require(get_membership(db, campaign_id, user), Role.dm)
    hm = HexMap(campaign_id=campaign_id, **body.model_dump())
    _validate_map_links(db, hm)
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
    _validate_map_links(db, hm)
    audit(db, "map.update", actor_id=user.id, campaign_id=hm.campaign_id, target_type="map", target_id=hm.id,
          **{k: str(v) if isinstance(v, uuid.UUID) else v for k, v in changes.items()})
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
        mq = mq.where(or_(MapMarker.visibility == Visibility.revealed.value, _known_marker(m.user.id)))
    cells = list(db.scalars(cq))
    markers = list(db.scalars(mq))
    if not dm and hm.kind == "hex":
        # A revealed marker on a hex players can't see would give the hex away. A marker their
        # character knows about shows anyway: knowing where it is is the point.
        seen = {(c.q, c.r) for c in cells}
        markers = [mk for mk in markers if (mk.q, mk.r) in seen or mk.visibility == Visibility.known.value]
    return MapView(
        map=_summaries(db, [hm], dm)[0],
        is_dm_view=dm,
        cells=[_cell_out(c, dm) for c in cells],
        markers=_markers_out(db, markers, m, dm),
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
    _require_hex(hm)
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


def _markers_out(db: Session, markers: list[MapMarker], mem: Membership, dm: bool) -> list[MarkerOut]:
    """Each marker with its links, keeping only links the viewer could follow: a hidden map or a
    chronicle entry they can't read is left out, so its name never reaches them."""
    from app.modules.journals.router import _visible_filter
    from app.modules.wiki.models import PageVisibility, WikiPage
    from app.modules.wiki.router import visible_filter as page_filter

    page_ids = {mk.link_page_id for mk in markers if mk.link_page_id}
    pages = {}
    if page_ids:
        q = select(WikiPage.id, WikiPage.title).where(WikiPage.id.in_(page_ids))
        if dm or not mem.is_dm:
            q = q.where(page_filter(mem))
        else:  # a DM previewing the player view
            q = q.where(WikiPage.visibility == PageVisibility.players.value)
        pages = dict(db.execute(q).all())
    map_ids = {mk.link_map_id for mk in markers if mk.link_map_id}
    entry_ids = {mk.link_entry_id for mk in markers if mk.link_entry_id}
    maps, entries = {}, {}
    if map_ids:
        q = select(HexMap.id, HexMap.name).where(HexMap.id.in_(map_ids))
        if not dm:
            q = q.where(HexMap.visible_to_players.is_(True))
        maps = dict(db.execute(q).all())
    if entry_ids:
        q = select(JournalEntry.id, JournalEntry.title).where(JournalEntry.id.in_(entry_ids))
        if dm or not mem.is_dm:
            q = q.where(_visible_filter(mem))
        else:  # a DM previewing the player view: what any other player could read
            q = q.where(JournalEntry.kind.in_([EntryKind.recollection.value, EntryKind.official.value]),
                        JournalEntry.status == EntryStatus.approved.value)
        entries = dict(db.execute(q).all())
    knowers = known_by(db, MarkerKnowledge, MarkerKnowledge.marker_id,
                       [mk.id for mk in markers if mk.visibility == Visibility.known.value]) if dm else {}
    out = []
    for mk in markers:
        o = MarkerOut(id=mk.id, q=mk.q, r=mk.r, x=mk.x, y=mk.y, kind=mk.kind, symbol=mk.symbol, label=mk.label,
                      description=mk.description, visibility=mk.visibility,
                      known_by=[c.id for c in knowers.get(mk.id, [])], known_by_names=[c.name for c in knowers.get(mk.id, [])])
        if mk.link_map_id in maps:
            o.link_map_id, o.link_map_name = mk.link_map_id, maps[mk.link_map_id]
        if mk.link_entry_id in entries:
            o.link_entry_id, o.link_entry_title = mk.link_entry_id, entries[mk.link_entry_id]
        if mk.link_page_id in pages:
            o.link_page_id, o.link_page_title = mk.link_page_id, pages[mk.link_page_id]
        out.append(o)
    return out


def _place_marker(db: Session, hm: HexMap, mk: MapMarker) -> None:
    """Check where a marker sits and what it links to."""
    if mk.symbol is not None:
        if mk.kind == "party":
            mk.symbol = None  # the party always shows its campfire
        else:
            mk.kind = SYMBOL_KIND[mk.symbol]
    if hm.kind == "image":
        if mk.x is None or mk.y is None:
            raise HTTPException(422, "A pin on a picture map needs x and y")
        mk.q = mk.r = 0
    else:
        if mk.x is not None or mk.y is not None:
            raise HTTPException(422, "Markers on hex maps are placed by hex, not x and y")
        _check_bounds(hm, mk.q, mk.r)
    if mk.link_map_id is not None:
        target = db.get(HexMap, mk.link_map_id)
        if target is None or target.campaign_id != hm.campaign_id or target.id == hm.id:
            raise HTTPException(422, "Unknown map to link to")
    if mk.link_entry_id is not None:
        e = db.get(JournalEntry, mk.link_entry_id)
        if e is None or e.campaign_id != hm.campaign_id:
            raise HTTPException(422, "Unknown chronicle entry to link to")
    if mk.link_page_id is not None:
        from app.modules.wiki.models import WikiPage

        p = db.get(WikiPage, mk.link_page_id)
        if p is None or p.campaign_id != hm.campaign_id:
            raise HTTPException(422, "Unknown wiki page to link to")


def _known_marker(user_id: uuid.UUID):
    return and_(MapMarker.visibility == Visibility.known.value,
                MapMarker.id.in_(known_to_me(MarkerKnowledge, MarkerKnowledge.marker_id, user_id)))


def _set_marker_known(db: Session, hm: HexMap, mk: MapMarker, ids: list[uuid.UUID], tell_all: bool = False) -> None:
    added = set_known(db, MarkerKnowledge, "marker_id", mk.id, hm.campaign_id, ids)
    if tell_all:
        added = list(db.scalars(select(Character).where(Character.id.in_(ids)))) if ids else []
    if mk.visibility == Visibility.known.value and added:
        where = f"/c/{hm.campaign_id}/map?map={hm.id}" + (f"&at={mk.q},{mk.r}" if hm.kind == "hex" else f"&pin={mk.id}")
        tell(db, hm.campaign_id, added, f"{mk.label} on {hm.name}", where)


@router.get("/campaigns/{campaign_id}/markers", response_model=list[MarkerPlace])
def markers_linking_to(campaign_id: uuid.UUID, page: uuid.UUID, user: CurrentUser, db: DB) -> list[MarkerPlace]:
    """Markers and pins that link to a wiki page, for that page's "On the map" list. Players get
    only markers they could see on the map itself: revealed, on a map shown to them, and on a hex
    revealed to them."""
    from app.modules.wiki.models import WikiPage
    from app.modules.wiki.router import visible_filter as page_filter

    m = get_membership(db, campaign_id, user)
    if db.scalar(select(WikiPage.id).where(WikiPage.id == page, WikiPage.campaign_id == campaign_id,
                                           page_filter(m))) is None:
        raise HTTPException(404, "Page not found")
    q = (
        select(MapMarker, HexMap)
        .join(HexMap, HexMap.id == MapMarker.map_id)
        .where(HexMap.campaign_id == campaign_id, MapMarker.link_page_id == page)
        .order_by(HexMap.created_at, MapMarker.label)
    )
    if not m.is_dm:
        revealed_hex = select(HexCell.id).where(
            HexCell.map_id == MapMarker.map_id, HexCell.q == MapMarker.q, HexCell.r == MapMarker.r,
            HexCell.visibility == Visibility.revealed.value,
        ).exists()
        q = q.where(HexMap.visible_to_players.is_(True), or_(
            and_(MapMarker.visibility == Visibility.revealed.value, or_(HexMap.kind == "image", revealed_hex)),
            _known_marker(m.user.id)))
    return [
        MarkerPlace(id=mk.id, label=mk.label, kind=mk.kind, symbol=mk.symbol, map_id=hm.id, map_name=hm.name,
                    map_kind=hm.kind, q=mk.q, r=mk.r)
        for mk, hm in db.execute(q).all()
    ]


@router.post("/maps/{map_id}/markers", response_model=MarkerOut, status_code=201)
def create_marker(map_id: uuid.UUID, body: MarkerIn, user: CurrentUser, db: DB) -> MarkerOut:
    hm, m = _load_map(db, map_id, user)
    require(m, Role.dm)
    mk = MapMarker(map_id=map_id, **body.model_dump(exclude={"known_by"}))
    _place_marker(db, hm, mk)
    db.add(mk)
    db.flush()
    _set_marker_known(db, hm, mk, body.known_by)
    audit(db, "map.marker.create", actor_id=user.id, campaign_id=hm.campaign_id, target_type="marker",
          target_id=mk.id)
    db.commit()
    publish(hm.campaign_id, "map.updated", map_id=map_id)
    return _markers_out(db, [mk], m, True)[0]


def _load_marker(db: Session, marker_id: uuid.UUID, user) -> tuple[MapMarker, HexMap, Membership]:
    mk = db.get(MapMarker, marker_id)
    if mk is None:
        raise HTTPException(404, "Marker not found")
    hm, m = _load_map(db, mk.map_id, user)
    require(m, Role.dm)
    return mk, hm, m


@router.patch("/markers/{marker_id}", response_model=MarkerOut)
def update_marker(marker_id: uuid.UUID, body: MarkerPatch, user: CurrentUser, db: DB) -> MarkerOut:
    mk, hm, m = _load_marker(db, marker_id, user)
    changes = body.model_dump(exclude_unset=True)
    known = changes.pop("known_by", None)
    if "kind" in changes and "symbol" not in changes and mk.symbol and SYMBOL_KIND[mk.symbol] != changes["kind"]:
        changes["symbol"] = None  # a new kind with no symbol: drop the old kind's symbol
    for k, v in changes.items():
        setattr(mk, k, v)
    _place_marker(db, hm, mk)
    if known is not None:
        _set_marker_known(db, hm, mk, known)
    elif changes.get("visibility") == Visibility.known.value:
        _set_marker_known(db, hm, mk, [c.id for c in known_by(db, MarkerKnowledge, MarkerKnowledge.marker_id,
                                                                [mk.id])[mk.id]], tell_all=True)
    audit(db, "map.marker.update", actor_id=user.id, campaign_id=hm.campaign_id, target_type="marker",
          target_id=mk.id, fields=sorted(changes))
    db.commit()
    publish(hm.campaign_id, "map.updated", map_id=hm.id)
    return _markers_out(db, [mk], m, True)[0]


@router.delete("/markers/{marker_id}", status_code=204)
def delete_marker(marker_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    mk, hm, _ = _load_marker(db, marker_id, user)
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
