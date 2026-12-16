import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin, utcnow


class ProposalStatus(enum.StrEnum):
    open = "open"  # waiting for a DM
    claimed = "claimed"  # a DM took it on; adventure_id is the draft they made from it
    declined = "declined"  # a DM said no, with a reason
    withdrawn = "withdrawn"  # its author took it back


class AdventureProposal(IdMixin, TimestampMixin, Base):
    """An adventure a player would like to go on. Other players can say they're in; a DM claims it,
    which turns it into a draft adventure they own and finish off."""

    __tablename__ = "adventure_proposals"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    pitch: Mapped[str] = mapped_column(Text, default="")
    destination: Mapped[str] = mapped_column(String(160), default="")
    hub_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("hubs.id", ondelete="SET NULL"))
    level_min: Mapped[int] = mapped_column(Integer, default=1)
    level_max: Mapped[int] = mapped_column(Integer, default=20)
    when: Mapped[str] = mapped_column(String(200), default="")  # free text: "weekday evenings"
    status: Mapped[str] = mapped_column(String(12), default=ProposalStatus.open.value, index=True)
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decline_reason: Mapped[str] = mapped_column(String(500), default="")
    adventure_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("adventures.id", ondelete="SET NULL"), index=True
    )


class ProposalInterest(IdMixin, Base):
    """A player who would join, and with which character."""

    __tablename__ = "proposal_interest"
    __table_args__ = (UniqueConstraint("proposal_id", "user_id", name="uq_proposal_interest_user"),)

    proposal_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("adventure_proposals.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    character_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("characters.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
