import uuid

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, JSONType, TimestampMixin


class RandomTable(IdMixin, TimestampMixin, Base):
    """A DM's table of encounters, weather, rumours or anything else, rolled by weight.

    Entry text can hold dice ("{2d6} goblins") and other tables ("[[Forest weather]]"), which are
    rolled too. A table can be limited to some terrains (tile categories or tile keys) and to the
    area around a hub, so rolling for a hex picks the tables that fit it."""

    __tablename__ = "random_tables"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(12), default="encounter")  # encounter | weather | rumour | other
    description: Mapped[str] = mapped_column(Text, default="")
    # Percent chance that anything happens at all (a 1-in-6 encounter check is 17). 100 = always.
    chance: Mapped[int] = mapped_column(Integer, default=100)
    # [{"text", "weight"}]
    entries: Mapped[list[dict]] = mapped_column(JSONType, default=list)
    # Empty = everywhere. Matched against a hex's tile category or key, case-insensitively.
    terrains: Mapped[list[str]] = mapped_column(JSONType, default=list)
    hub_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("hubs.id", ondelete="SET NULL"))
    hub_radius: Mapped[int] = mapped_column(Integer, default=3)


class RandomRoll(IdMixin, TimestampMixin, Base):
    """A roll a DM made, kept so they can look back at what came up."""

    __tablename__ = "random_rolls"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    table_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("random_tables.id", ondelete="SET NULL"))
    table_name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(12))
    result: Mapped[str] = mapped_column(Text, default="")  # "" = nothing happened (failed the chance)
    map_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("maps.id", ondelete="SET NULL"))
    q: Mapped[int | None] = mapped_column(Integer)
    r: Mapped[int | None] = mapped_column(Integer)
    rolled_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    lead_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"))
