import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

VisibilityT = Literal["unknown", "revealed", "dm_only"]


class MapIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    orientation: Literal["pointy", "flat"] = "pointy"
    hex_scale_miles: float = Field(default=6.0, gt=0, le=1000)
    cols: int = Field(default=31, ge=1, le=200)
    rows: int = Field(default=31, ge=1, le=200)
    visible_to_players: bool = True


class MapPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    hex_scale_miles: float | None = Field(default=None, gt=0, le=1000)
    cols: int | None = Field(default=None, ge=1, le=200)
    rows: int | None = Field(default=None, ge=1, le=200)
    visible_to_players: bool | None = None


class MapSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    campaign_id: uuid.UUID
    name: str
    orientation: str
    hex_scale_miles: float
    cols: int
    rows: int
    visible_to_players: bool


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


class MarkerIn(BaseModel):
    q: int
    r: int
    kind: Literal["settlement", "dungeon", "landmark", "poi"] = "poi"
    label: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=10000)
    visibility: VisibilityT = "unknown"


class MarkerPatch(BaseModel):
    kind: Literal["settlement", "dungeon", "landmark", "poi"] | None = None
    label: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=10000)
    visibility: VisibilityT | None = None


class MarkerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    q: int
    r: int
    kind: str
    label: str
    description: str
    visibility: VisibilityT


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
