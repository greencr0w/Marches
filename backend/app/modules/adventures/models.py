import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, JSONType, TimestampMixin


class AdventureStatus(enum.StrEnum):
    draft = "draft"  # with publish_at set and in the future, shown as "scheduled"
    open = "open"  # published; "full" when confirmed seats are taken
    completed = "completed"
    cancelled = "cancelled"


class SignupStatus(enum.StrEnum):
    pending = "pending"  # awaiting DM approval
    confirmed = "confirmed"
    waitlisted = "waitlisted"
    withdrawn = "withdrawn"
    rejected = "rejected"
    attended = "attended"  # set when the adventure is completed
    no_show = "no_show"


ACTIVE_SIGNUP = (SignupStatus.pending.value, SignupStatus.confirmed.value, SignupStatus.waitlisted.value)


class Adventure(IdMixin, TimestampMixin, Base):
    __tablename__ = "adventures"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    dm_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    summary: Mapped[str] = mapped_column(Text, default="")
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    duration_minutes: Mapped[int] = mapped_column(Integer, default=240)
    min_players: Mapped[int] = mapped_column(Integer, default=3)
    max_players: Mapped[int] = mapped_column(Integer, default=5)
    level_min: Mapped[int] = mapped_column(Integer, default=1)
    level_max: Mapped[int] = mapped_column(Integer, default=20)
    start_hex_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("hex_cells.id", ondelete="SET NULL"))
    destination: Mapped[str] = mapped_column(String(160), default="")
    vtt_url: Mapped[str] = mapped_column(String(500), default="")
    tags: Mapped[list[str]] = mapped_column(JSONType, default=list)
    status: Mapped[str] = mapped_column(String(20), default=AdventureStatus.draft.value, index=True)
    publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    signup_mode: Mapped[str] = mapped_column(String(10), default="auto")  # auto | approval
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_reason: Mapped[str] = mapped_column(Text, default="")
    cloned_from_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("adventures.id", ondelete="SET NULL"))
    # Set by the Discord bot: the forum thread (same id as its first message) and scheduled event.
    discord_message_id: Mapped[str | None] = mapped_column(String(32))
    discord_event_id: Mapped[str | None] = mapped_column(String(32))
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Gating: players see an adventure only once its hub is discovered and every prerequisite is met
    # ({"kind": "hex" | "hub" | "rumour" | "quest" | "quest_done", "id": "<uuid>"}), unless the DM
    # overrides. See app.modules.hubs.gating.
    hub_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("hubs.id", ondelete="SET NULL"), index=True)
    prerequisites: Mapped[list[dict]] = mapped_column(JSONType, default=list, server_default="[]")
    gate_override: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # When players were first told it is open (alerts, Discord). Gated adventures wait until unlocked.
    announced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Signup(IdMixin, TimestampMixin, Base):
    __tablename__ = "signups"
    __table_args__ = (
        # One live signup per player per adventure (withdrawn/rejected rows are kept as history).
        Index(
            "uq_signups_live_user", "adventure_id", "user_id", unique=True,
            postgresql_where=text("status IN ('pending','confirmed','waitlisted','attended','no_show')"),
        ),
    )

    adventure_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("adventures.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    character_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("characters.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20))
    note: Mapped[str] = mapped_column(String(500), default="")
    # When the player joined the queue; waitlist order (fifo) uses this, never updated_at.
    queued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Availability(IdMixin, TimestampMixin, Base):
    """A player's usual weekly availability, as hour slots in the campaign's time zone."""

    __tablename__ = "availability"
    __table_args__ = (UniqueConstraint("campaign_id", "user_id", name="uq_availability_campaign_user"),)

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # Each entry is weekday*24 + hour (0 = Monday 00:00 ... 167 = Sunday 23:00).
    slots: Mapped[list[int]] = mapped_column(JSONType, default=list)
