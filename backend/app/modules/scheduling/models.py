import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, JSONType, TimestampMixin


class CalendarFeed(IdMixin, TimestampMixin, Base):
    """A member's private calendar address (iCal). Anyone with the link can read it, so it can be reset."""

    __tablename__ = "calendar_feeds"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    token: Mapped[str] = mapped_column(String(64), unique=True)
    last_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AdventureSeries(IdMixin, TimestampMixin, Base):
    """An adventure that repeats ("every Thursday at 19:00"). The latest adventure in the series is the
    template for the next one, so a DM's edits carry forward."""

    __tablename__ = "adventure_series"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    dm_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # Where the series started: its local start time and weekday are the pattern.
    anchor_local: Mapped[str] = mapped_column(String(16))  # 2026-12-24T19:00 in the campaign's time zone
    every_weeks: Mapped[int] = mapped_column(Integer, default=1)
    # Each occurrence is posted (opened for signups) this many days before it starts.
    post_days_before: Mapped[int] = mapped_column(Integer, default=7)
    until: Mapped[date | None] = mapped_column(Date)
    max_occurrences: Mapped[int | None] = mapped_column(Integer)
    # Occurrence number (0 = the anchor) of the next adventure to create.
    next_index: Mapped[int] = mapped_column(Integer, default=1)
    created_count: Mapped[int] = mapped_column(Integer, default=1)
    skip_dates: Mapped[list[str]] = mapped_column(JSONType, default=list)  # local dates, 2026-12-31
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TimePoll(IdMixin, TimestampMixin, Base):
    """A DM offers a few times for a draft adventure; players say which they can make."""

    __tablename__ = "time_polls"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    adventure_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("adventures.id", ondelete="CASCADE"), index=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # Shown to players instead of the draft itself, so nothing hidden on the adventure leaks.
    title: Mapped[str] = mapped_column(String(160))
    note: Mapped[str] = mapped_column(Text, default="")
    options: Mapped[list[str]] = mapped_column(JSONType, default=list)  # ISO datetimes, UTC
    closes_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | closed | cancelled
    chosen: Mapped[int | None] = mapped_column(Integer)


class TimePollVote(IdMixin, TimestampMixin, Base):
    __tablename__ = "time_poll_votes"
    __table_args__ = (UniqueConstraint("poll_id", "user_id", name="uq_time_poll_votes_poll_user"),)

    poll_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("time_polls.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    choices: Mapped[list[int]] = mapped_column(JSONType, default=list)
    note: Mapped[str] = mapped_column(String(200), default="")
