import enum
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, TimestampMixin


class EntryKind(enum.StrEnum):
    recollection = "recollection"  # player-written, unverified until a DM approves it
    official = "official"  # DM-written canon
    dm_private = "dm_private"  # DM-only preparation and secrets


class EntryStatus(enum.StrEnum):
    draft = "draft"
    submitted = "submitted"
    approved = "approved"
    rejected = "rejected"


class JournalEntry(IdMixin, TimestampMixin, Base):
    __tablename__ = "journal_entries"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default=EntryStatus.draft.value)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    session_date: Mapped[date | None] = mapped_column(Date)
    review_note: Mapped[str] = mapped_column(Text, default="")
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    links: Mapped[list["JournalLink"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class JournalLink(IdMixin, Base):
    """Links an entry to a world record (a hex for now; NPCs, quests and locations later)."""

    __tablename__ = "journal_links"
    __table_args__ = (UniqueConstraint("entry_id", "entity_type", "entity_id", name="uq_journal_links_entity"),)

    entry_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("journal_entries.id", ondelete="CASCADE"), index=True)
    entity_type: Mapped[str] = mapped_column(String(30))
    entity_id: Mapped[uuid.UUID] = mapped_column()
