import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, JSONType, utcnow


class DiscordOutbox(IdMixin, Base):
    """Work for the Discord bot, written in the same transaction as the change that caused it.

    kind:
      adventure  - create or edit the adventure's forum post and scheduled event (ref_id = adventure)
      character  - create or edit the character's approval thread (ref_id = character)
      member     - add/remove mapped Discord roles for one user (ref_id = user)
      sync       - reconcile roles for every member of the campaign
      post       - send payload["content"] to payload["channel_id"]
      archive    - archive payload["thread_id"] (e.g. a deleted character's thread)

    adventure/character/member are built from current data when the bot fetches them, so several
    changes in a row become one Discord edit.
    """

    __tablename__ = "discord_outbox"

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    ref_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    payload: Mapped[dict] = mapped_column(JSONType, default=dict)
    # When the bot last took it; re-offered if not acknowledged within a few minutes.
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(Text, default="")
