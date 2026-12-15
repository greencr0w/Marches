import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin


class CatchupMark(IdMixin, Base):
    """When a member last marked a campaign's news as read: the default start of their digest."""

    __tablename__ = "catchup_marks"
    __table_args__ = (UniqueConstraint("campaign_id", "user_id", name="uq_catchup_marks_campaign_user"),)

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
