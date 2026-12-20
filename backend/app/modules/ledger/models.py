import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin, utcnow

XP = "xp"
GOLD = "gp"
# Levels handed out by the DM in milestone campaigns.
LEVELS = "lvl"


class Currency(IdMixin, TimestampMixin, Base):
    """XP and every currency a campaign tracks. 'xp', 'gp' and 'lvl' (milestone levels) always exist and
    can't be removed."""

    __tablename__ = "currencies"
    __table_args__ = (UniqueConstraint("campaign_id", "key", name="uq_currencies_campaign_key"),)

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(60))
    system: Mapped[bool] = mapped_column(Boolean, default=False)
    transferable: Mapped[bool] = mapped_column(Boolean, default=True)
    # Downtime-style currencies can reset to a fixed amount every week or month.
    reset_period: Mapped[str] = mapped_column(String(10), default="none")  # none | weekly | monthly
    reset_to: Mapped[int] = mapped_column(Integer, default=0)
    last_reset_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    position: Mapped[int] = mapped_column(Integer, default=0)


class EntryKind(enum.StrEnum):
    reward = "reward"  # handed out after an adventure
    manual = "manual"  # DM adjustment
    correction = "correction"  # reverses or amends an earlier entry
    transfer = "transfer"  # between characters
    reset = "reset"  # scheduled reset
    purchase = "purchase"  # bought from a shop
    sale = "sale"  # sold to a shop
    trade = "trade"  # player-to-player trade
    loot = "loot"  # handed out with items from a loot table
    downtime = "downtime"  # spent or earned on a downtime activity


class LedgerEntry(IdMixin, Base):
    """Append-only. Balances are starting values plus the sum of entries; nothing is ever edited."""

    __tablename__ = "ledger_entries"

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    character_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("characters.id", ondelete="CASCADE"), index=True)
    currency_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("currencies.id", ondelete="RESTRICT"), index=True)
    amount: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text, default="")
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    adventure_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("adventures.id", ondelete="SET NULL"), index=True)
    corrects_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ledger_entries.id", ondelete="SET NULL"))
    # Pairs the two halves of a transfer, or links entries to their economy transaction (economy_txns.id).
    transfer_group: Mapped[uuid.UUID | None] = mapped_column(index=True)
