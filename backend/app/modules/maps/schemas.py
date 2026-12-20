import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.modules.maps.symbols import SYMBOL_KIND

VisibilityT = Literal["unknown", "revealed", "dm_only"]
# Markers can also be known only to some characters.
MarkerVisT = Literal["unknown", "revealed", "dm_only", "known"]


class MapIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["hex", "image"] = "hex"
    orientation: Literal["pointy", "flat"] = "pointy"
    hex_scale_miles: float = Field(default=6.0, gt=0, le=1000)
    cols: int = Field(default=31, ge=1, le=200)
    rows: int = Field(default=31, ge=1, le=200)
    visible_to_players: bool = True
    image_id: uuid.UUID | None = None  # required for picture maps: upload to /media/maps first
    parent_map_id: uuid.UUID | None = None
    parent_q: int | None = None
    parent_r: int | None = None


class MapPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    hex_scale_miles: float | None = Field(default=None, gt=0, le=1000)
    cols: int | None = Field(default=None, ge=1, le=200)
    rows: int | None = Field(default=None, ge=1, le=200)
    visible_to_players: bool | None = None
    image_id: uuid.UUID | None = None
    # Send all three (or all three as null to unlink).
    parent_map_id: uuid.UUID | None = None
    parent_q: int | None = None
    parent_r: int | None = None


class MapSummary(BaseModel):
    """For players, parent_* is null unless the parent hex is revealed to them."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    campaign_id: uuid.UUID
    name: str
    kind: Literal["hex", "image"]
    orientation: str
    hex_scale_miles: float
    cols: int
    rows: int
    visible_to_players: bool
    image_id: uuid.UUID | None = None
    image_width: int | None = None
    image_height: int | None = None
    parent_map_id: uuid.UUID | None = None
    parent_q: int | None = None
    parent_r: int | None = None


class TileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    campaign_id: uuid.UUID | None
    key: str
    name: str
    category: str
    color: str
    glyph: str
    image_id: uuid.UUID | None
    dm_only: bool


class TileIn(BaseModel):
    key: str = Field(min_length=1, max_length=60, pattern=r"^[a-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=80)
    category: str = Field(min_length=1, max_length=40)
    color: str = Field(default="#cccccc", pattern=r"^#[0-9a-fA-F]{6}$")
    glyph: str = Field(default="", max_length=8)
    image_id: uuid.UUID | None = None
    dm_only: bool = False


class TilePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    glyph: str | None = Field(default=None, max_length=8)
    dm_only: bool | None = None


class CellIn(BaseModel):
    tile_id: uuid.UUID | None = None
    rotation: int = Field(default=0, ge=0, le=5)
    visibility: VisibilityT = "unknown"
    label: str = Field(default="", max_length=120)
    dm_notes: str = Field(default="", max_length=10000)


class CellAt(CellIn):
    q: int
    r: int


class CellBatchIn(BaseModel):
    """Several hexes in one go: a painted stroke, a flood fill, or an undo."""

    set: list[CellAt] = Field(default_factory=list, max_length=5000)
    clear: list["Coord"] = Field(default_factory=list, max_length=5000)


class CellOut(BaseModel):
    id: uuid.UUID
    q: int
    r: int
    tile_id: uuid.UUID | None
    rotation: int
    visibility: VisibilityT
    label: str
    dm_notes: str | None = None  # DMs only
    revealed_at: datetime | None


MarkerKindT = Literal["settlement", "dungeon", "landmark", "poi", "party"]


def _check_symbol(v: str | None) -> str | None:
    if v is not None and v not in SYMBOL_KIND:
        raise ValueError(f"Unknown marker symbol {v!r}")
    return v


# A symbol (city, cave, shrine...) picks the icon and size; it also sets the marker's kind.
SymbolT = Annotated[str | None, AfterValidator(_check_symbol)]
Fraction = Field(default=None, ge=0, le=1)


class MarkerIn(BaseModel):
    # Hex maps place markers by hex; picture maps by x and y, fractions of the picture's size.
    q: int = 0
    r: int = 0
    x: float | None = Fraction
    y: float | None = Fraction
    kind: MarkerKindT = "poi"
    symbol: SymbolT = None
    label: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=10000)
    visibility: MarkerVisT = "unknown"
    known_by: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    link_map_id: uuid.UUID | None = None
    link_entry_id: uuid.UUID | None = None
    link_page_id: uuid.UUID | None = None


class MarkerPatch(BaseModel):
    kind: MarkerKindT | None = None
    symbol: SymbolT = None
    label: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=10000)
    visibility: MarkerVisT | None = None
    known_by: list[uuid.UUID] | None = Field(default=None, max_length=200)
    # Moving a marker, e.g. the party's position after a session.
    q: int | None = None
    r: int | None = None
    x: float | None = Fraction
    y: float | None = Fraction
    link_map_id: uuid.UUID | None = None
    link_entry_id: uuid.UUID | None = None
    link_page_id: uuid.UUID | None = None


class MarkerOut(BaseModel):
    """Links are null for viewers who can't open what they point at."""

    id: uuid.UUID
    q: int
    r: int
    x: float | None
    y: float | None
    kind: str
    symbol: str | None = None
    label: str
    description: str
    visibility: MarkerVisT
    known_by: list[uuid.UUID] = []  # "known" markers, DMs only
    known_by_names: list[str] = []
    link_map_id: uuid.UUID | None = None
    link_map_name: str | None = None
    link_entry_id: uuid.UUID | None = None
    link_entry_title: str | None = None
    link_page_id: uuid.UUID | None = None
    link_page_title: str | None = None


class MarkerPlace(BaseModel):
    """Where a marker that links to a wiki page sits, for the page's "On the map" list."""

    id: uuid.UUID
    label: str
    kind: str
    symbol: str | None = None
    map_id: uuid.UUID
    map_name: str
    map_kind: Literal["hex", "image"]
    q: int
    r: int


class MapView(BaseModel):
    map: MapSummary
    is_dm_view: bool
    cells: list[CellOut]
    markers: list[MarkerOut]


class Coord(BaseModel):
    q: int
    r: int


class RevealIn(BaseModel):
    cells: list[Coord] = Field(min_length=1, max_length=2000)
    reveal: bool = True


CellBatchIn.model_rebuild()


# ---- player cartography ----------------------------------------------------

SketchKindT = Literal["route", "site"]
SketchStatusT = Literal["draft", "submitted", "accepted", "rejected"]
Point = tuple[int, int]


class SketchIn(BaseModel):
    kind: SketchKindT
    label: str = Field(min_length=1, max_length=120)
    note: str = Field(default="", max_length=2000)
    points: list[Point] = Field(min_length=1, max_length=500)
    submit: bool = False  # send straight to the DMs instead of keeping a draft


class SketchPatch(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=120)
    note: str | None = Field(default=None, max_length=2000)
    points: list[Point] | None = Field(default=None, min_length=1, max_length=500)


class SketchReview(BaseModel):
    accept: bool
    note: str = Field(default="", max_length=2000)
    # Accepting a suspected site can also place an official, revealed marker on that hex.
    make_marker: Literal["settlement", "dungeon", "landmark", "poi"] | None = None


class SketchOut(BaseModel):
    id: uuid.UUID
    map_id: uuid.UUID
    kind: SketchKindT
    label: str
    note: str
    points: list[Point]
    status: SketchStatusT
    author_id: uuid.UUID | None
    author_name: str
    mine: bool
    review_note: str
    reviewed_at: datetime | None
    created_at: datetime
