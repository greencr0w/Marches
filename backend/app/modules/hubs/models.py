import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin


class Hub(IdMixin, TimestampMixin, Base):
    """A hub town. Players see it, and the adventures that start from it, once it is discovered.

    Discovery is campaign-wide: once any party finds a hub, every player in the campaign knows it.
    """

    __tablename__ = "hubs"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    summary: Mapped[str] = mapped_column(Text, default="")  # what players see once discovered
    dm_notes: Mapped[str] = mapped_column(Text, default="")
    hex_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("hex_cells.id", ondelete="SET NULL"))
    image_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("media_files.id", ondelete="SET NULL"))
    discovered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    discovered_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # Discover the hub automatically when its hex is revealed on the map. Hiding a discovered hub by
    # hand turns this off, so the reveal doesn't immediately undo the DM's choice.
    discover_with_hex: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class HubDM(IdMixin, TimestampMixin, Base):
    """A DM who runs a hub: edits it, decides its discovery, and owns its quests and rumours."""

    __tablename__ = "hub_dms"
    __table_args__ = (UniqueConstraint("hub_id", "user_id", name="uq_hub_dms_hub_user"),)

    hub_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hubs.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


class LeadKind(enum.StrEnum):
    quest = "quest"
    rumour = "rumour"


class QuestStatus(enum.StrEnum):
    open = "open"
    completed = "completed"
    failed = "failed"


class Lead(IdMixin, TimestampMixin, Base):
    """A quest or rumour. Secret until a DM marks it known; adventures can require one."""

    __tablename__ = "leads"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    hub_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("hubs.id", ondelete="SET NULL"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text, default="")
    dm_notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default=QuestStatus.open.value)  # quests only
    known_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
