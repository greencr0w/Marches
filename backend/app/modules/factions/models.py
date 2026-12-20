import uuid

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, JSONType, TimestampMixin

DEFAULT_RANKS = [
    {"name": "Hostile", "min": -50, "price_percent": 150},
    {"name": "Unfriendly", "min": -10, "price_percent": 115},
    {"name": "Neutral", "min": 0, "price_percent": 100},
    {"name": "Friendly", "min": 10, "price_percent": 95},
    {"name": "Honoured", "min": 25, "price_percent": 90},
    {"name": "Exalted", "min": 50, "price_percent": 80},
]


class Faction(IdMixin, TimestampMixin, Base):
    """A guild, temple, noble house or band of outlaws whose opinion of each character is tracked."""

    __tablename__ = "factions"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    summary: Mapped[str] = mapped_column(Text, default="")
    wiki_page_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("wiki_pages.id", ondelete="SET NULL"))
    # Hidden factions (a secret cult) are tracked by DMs but not shown to players.
    visible: Mapped[bool] = mapped_column(Boolean, default=True)
    # [{"name", "min", "price_percent"}], lowest first: a standing takes the highest rank it reaches.
    ranks: Mapped[list[dict]] = mapped_column(JSONType, default=lambda: [dict(r) for r in DEFAULT_RANKS])


class ReputationEntry(IdMixin, TimestampMixin, Base):
    """One change to a character's standing with a faction. Mistakes are fixed with another entry."""

    __tablename__ = "reputation_entries"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    faction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("factions.id", ondelete="CASCADE"), index=True)
    character_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("characters.id", ondelete="CASCADE"), index=True)
    amount: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(500), default="")
    adventure_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("adventures.id", ondelete="SET NULL"))
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
