import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin


class Handout(IdMixin, TimestampMixin, Base):
    """A letter, map scrap or picture a DM gives to some characters: a session's party, chosen
    characters, or everyone. Hidden from players until released."""

    __tablename__ = "handouts"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    adventure_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("adventures.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text, default="")
    image_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("media_files.id", ondelete="SET NULL"))
    # party: the adventure's confirmed players when it is released | characters: chosen ones | everyone
    audience: Mapped[str] = mapped_column(String(12), default="party")
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class HandoutRecipient(Base):
    __tablename__ = "handout_recipients"

    handout_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("handouts.id", ondelete="CASCADE"), primary_key=True)
    character_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("characters.id", ondelete="CASCADE"), primary_key=True,
                                                    index=True)
