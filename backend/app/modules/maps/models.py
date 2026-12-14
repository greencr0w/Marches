import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin


class Visibility(enum.StrEnum):
    unknown = "unknown"  # placed by a DM, fogged for players until revealed
    revealed = "revealed"  # players can see it
    dm_only = "dm_only"  # DM layer only; bulk reveals skip it


class HexMap(IdMixin, TimestampMixin, Base):
    __tablename__ = "maps"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20), default="hex")
    orientation: Mapped[str] = mapped_column(String(10), default="pointy")  # pointy | flat
    hex_scale_miles: Mapped[float] = mapped_column(default=6.0)
    # Editable area in offset coordinates (columns x rows). Not a hard limit on the world.
    cols: Mapped[int] = mapped_column(Integer, default=31)
    rows: Mapped[int] = mapped_column(Integer, default=31)
    # False = DM prep map: players don't see it listed or opened at all.
    visible_to_players: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")

    __table_args__ = (CheckConstraint("orientation in ('pointy','flat')", name="orientation"),)


class TileDefinition(IdMixin, TimestampMixin, Base):
    """A terrain tile in the library. campaign_id NULL = built-in tile shared by every campaign."""

    __tablename__ = "tile_definitions"
    __table_args__ = (UniqueConstraint("campaign_id", "key", name="uq_tile_definitions_campaign_key"),)

    campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("campaigns.id", ondelete="CASCADE"), index=True
    )
    key: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(80))
    category: Mapped[str] = mapped_column(String(40))
    color: Mapped[str] = mapped_column(String(9), default="#cccccc")
    glyph: Mapped[str] = mapped_column(String(8), default="")
    image_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("media_files.id", ondelete="SET NULL"))
    # Hidden from players' tile list until a revealed hex uses it (e.g. "Lich's tower").
    dm_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class HexCell(IdMixin, TimestampMixin, Base):
    """One placed hex. (q, r) are axial coordinates; id stays stable when art changes."""

    __tablename__ = "hex_cells"
    __table_args__ = (
        UniqueConstraint("map_id", "q", "r", name="uq_hex_cells_map_qr"),
        CheckConstraint("rotation >= 0 and rotation < 6", name="rotation"),
    )

    map_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("maps.id", ondelete="CASCADE"), index=True)
    q: Mapped[int] = mapped_column(Integer)
    r: Mapped[int] = mapped_column(Integer)
    tile_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tile_definitions.id", ondelete="SET NULL"))
    rotation: Mapped[int] = mapped_column(Integer, default=0)
    visibility: Mapped[str] = mapped_column(String(10), default=Visibility.unknown.value)
    label: Mapped[str] = mapped_column(String(120), default="")
    dm_notes: Mapped[str] = mapped_column(Text, default="")
    revealed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revealed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class MapMarker(IdMixin, TimestampMixin, Base):
    """A point of interest on a hex. Its visibility is independent of the hex's terrain."""

    __tablename__ = "map_markers"

    map_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("maps.id", ondelete="CASCADE"), index=True)
    q: Mapped[int] = mapped_column(Integer)
    r: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(30), default="poi")  # settlement, dungeon, landmark, poi
    label: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    visibility: Mapped[str] = mapped_column(String(10), default=Visibility.unknown.value)


class SketchStatus(enum.StrEnum):
    draft = "draft"  # only the author sees it
    submitted = "submitted"  # waiting for a DM
    accepted = "accepted"  # shown to every player, still marked as player cartography
    rejected = "rejected"  # back with the author, with the DM's note


class MapSketch(IdMixin, TimestampMixin, Base):
    """Player cartography: a route or a suspected site drawn by a player on hexes they have seen.

    Kept apart from DM-placed hexes and markers so the map always shows which is which.
    """

    __tablename__ = "map_sketches"
    __table_args__ = (
        CheckConstraint("kind in ('route','site')", name="kind"),
        CheckConstraint("status in ('draft','submitted','accepted','rejected')", name="status"),
    )

    map_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("maps.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    label: Mapped[str] = mapped_column(String(120))
    note: Mapped[str] = mapped_column(Text, default="")
    # [[q, r], ...] in drawing order; a site has exactly one.
    points: Mapped[list] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(10), default=SketchStatus.draft.value)
    review_note: Mapped[str] = mapped_column(Text, default="")
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
