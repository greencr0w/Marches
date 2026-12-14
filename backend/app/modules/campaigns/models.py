import enum
import secrets
import uuid

from sqlalchemy import Boolean, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, TimestampMixin
from app.modules.users.models import User


class Role(enum.StrEnum):
    player = "player"
    dm = "dm"
    admin = "admin"

    @property
    def rank(self) -> int:
        return {"player": 1, "dm": 2, "admin": 3}[self.value]


def new_join_code() -> str:
    return secrets.token_urlsafe(9)


class Campaign(IdMixin, TimestampMixin, Base):
    __tablename__ = "campaigns"

    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    ruleset_key: Mapped[str] = mapped_column(String(50), default="dnd5e_2014")
    join_code: Mapped[str] = mapped_column(String(32), unique=True, default=new_join_code)
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    archived: Mapped[bool] = mapped_column(Boolean, default=False)

    members: Mapped[list["CampaignMember"]] = relationship(back_populates="campaign", cascade="all, delete-orphan")


class CampaignMember(IdMixin, TimestampMixin, Base):
    __tablename__ = "campaign_members"
    __table_args__ = (UniqueConstraint("campaign_id", "user_id", name="uq_campaign_members_campaign_user"),)

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20), default=Role.player.value)

    campaign: Mapped[Campaign] = relationship(back_populates="members")
    user: Mapped[User] = relationship()
