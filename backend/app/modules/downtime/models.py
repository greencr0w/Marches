import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, JSONType, TimestampMixin


class Tradesman(IdMixin, TimestampMixin, Base):
    """A smith, alchemist, sage or tavern keeper in a hub. Their downtime activities can only be
    done by characters staying in that hub: the campaign's stand-in for a bastion."""

    __tablename__ = "tradesmen"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    hub_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hubs.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))  # "Old Maud"
    trade: Mapped[str] = mapped_column(String(60), default="")  # "Herbalist"
    description: Mapped[str] = mapped_column(Text, default="")
    wiki_page_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("wiki_pages.id", ondelete="SET NULL"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class DowntimeActivity(IdMixin, TimestampMixin, Base):
    """Something characters can do between adventures: research, carousing, training, or crafting
    an item from a recipe. Costs come from the ledger (downtime days, gold), inputs and outputs from
    the item catalogue."""

    __tablename__ = "downtime_activities"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(10), default="activity")  # activity | craft
    costs: Mapped[dict] = mapped_column(JSONType, default=dict)  # {currency key: amount}
    inputs: Mapped[list[dict]] = mapped_column(JSONType, default=list)  # [{"item_id", "quantity"}] used up
    outputs: Mapped[list[dict]] = mapped_column(JSONType, default=list)  # [{"item_id", "quantity"}] gained
    rewards: Mapped[dict] = mapped_column(JSONType, default=dict)  # {currency key: amount} gained
    # Off: done the moment a player asks (costs paid, outputs given). On: a DM decides and can add more.
    needs_approval: Mapped[bool] = mapped_column(Boolean, default=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Offered by a hub's tradesman: only characters staying in that hub can do it.
    tradesman_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tradesmen.id", ondelete="CASCADE"), index=True)
    # A character can do it again only this many days after last asking (0 = any time).
    cooldown_days: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class DowntimeRequest(IdMixin, TimestampMixin, Base):
    __tablename__ = "downtime_requests"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    activity_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("downtime_activities.id", ondelete="SET NULL"))
    activity_name: Mapped[str] = mapped_column(String(120))  # kept if the activity is deleted
    character_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("characters.id", ondelete="CASCADE"), index=True)
    requested_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    times: Mapped[int] = mapped_column(default=1)  # e.g. craft three potions at once
    note: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending|done|rejected|withdrawn
    result: Mapped[str] = mapped_column(Text, default="")  # the DM's write-up of what happened
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    txn_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("economy_txns.id", ondelete="SET NULL"))
