"""Items, inventories and loot tables.

Inventories work like the rewards ledger: append-only entries whose sum is what a character holds.
Every change is part of an economy transaction (`EconomyTxn`), which also groups the matching
currency entries in the ledger (`LedgerEntry.transfer_group == EconomyTxn.id`). A mistake is fixed
by reversing the whole transaction, never by editing an entry.
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin, utcnow


class Item(IdMixin, TimestampMixin, Base):
    """A thing characters can own: catalogue entries, shop goods and one-off loot alike."""

    __tablename__ = "items"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(40), default="gear")
    rarity: Mapped[str] = mapped_column(String(20), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    # Listed value, the default shop price and the basis for selling to a shop.
    value: Mapped[int] = mapped_column(Integer, default=0)
    value_currency_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("currencies.id", ondelete="SET NULL"))
    attunement: Mapped[bool] = mapped_column(Boolean, default=False)
    consumable: Mapped[bool] = mapped_column(Boolean, default=False)
    # Hidden from players' catalogue (unfound loot). A character holding it can still see it.
    dm_only: Mapped[bool] = mapped_column(Boolean, default=False)
    # Items with history can't be deleted; archiving hides them from the catalogue and pickers.
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class TxnKind(enum.StrEnum):
    grant = "grant"  # DM hands out items and/or currency
    loot = "loot"  # same, from a loot table or an adventure
    remove = "remove"  # DM takes an item away
    use = "use"  # player used up or threw away an item
    purchase = "purchase"
    sale = "sale"
    trade = "trade"
    reversal = "reversal"  # undoes another transaction
    downtime = "downtime"  # a downtime activity or crafting: costs paid, results handed out


class EconomyTxn(IdMixin, Base):
    """One economy action. Groups its inventory and ledger entries; makes retries safe (request_id)."""

    __tablename__ = "economy_txns"
    __table_args__ = (UniqueConstraint("campaign_id", "request_id", name="uq_economy_txns_campaign_request"),)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    character_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("characters.id", ondelete="CASCADE"), index=True
    )
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    adventure_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("adventures.id", ondelete="SET NULL"))
    summary: Mapped[str] = mapped_column(Text, default="")
    # Sent by the browser with every write, so a retried or doubled request is answered, not repeated.
    request_id: Mapped[uuid.UUID | None] = mapped_column()
    shop_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("shops.id", ondelete="SET NULL"), index=True)
    reverses_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("economy_txns.id", ondelete="SET NULL"))
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InventoryEntry(IdMixin, Base):
    """Append-only. What a character holds is the sum of its entries per item."""

    __tablename__ = "inventory_entries"

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    character_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("characters.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("items.id", ondelete="RESTRICT"), index=True)
    quantity: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text, default="")
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    txn_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("economy_txns.id", ondelete="CASCADE"), index=True)
    corrects_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("inventory_entries.id", ondelete="SET NULL"))


class LootTable(IdMixin, TimestampMixin, Base):
    __tablename__ = "loot_tables"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    rolls: Mapped[int] = mapped_column(Integer, default=1)  # weighted picks per roll


class LootEntry(IdMixin, Base):
    """One line of a loot table: an item or an amount of currency."""

    __tablename__ = "loot_entries"

    table_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("loot_tables.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"))
    currency_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("currencies.id", ondelete="CASCADE"))
    min_qty: Mapped[int] = mapped_column(Integer, default=1)
    max_qty: Mapped[int] = mapped_column(Integer, default=1)
    weight: Mapped[int] = mapped_column(Integer, default=1)
    always: Mapped[bool] = mapped_column(Boolean, default=False)  # included on every roll, besides the picks
    position: Mapped[int] = mapped_column(Integer, default=0)


class Shop(IdMixin, TimestampMixin, Base):
    __tablename__ = "shops"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    keeper: Mapped[str] = mapped_column(String(120), default="")
    # The hub town it stands in. Players only see it once that hub is discovered.
    hub_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("hubs.id", ondelete="SET NULL"), index=True)
    visible: Mapped[bool] = mapped_column(Boolean, default=True)  # off: DMs only, e.g. while stocking it
    is_open: Mapped[bool] = mapped_column(Boolean, default=True)  # closed shops can be browsed, not used
    buys_items: Mapped[bool] = mapped_column(Boolean, default=True)
    # What the shop pays for an item, as a percentage of its price here (or of its listed value).
    sell_rate: Mapped[int] = mapped_column(Integer, default=50)
    # Prices follow the buyer's standing with this faction (its rank's price_percent).
    faction_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("factions.id", ondelete="SET NULL"))


class ShopStock(IdMixin, Base):
    """An item a shop sells, at its own price. stock None = unlimited."""

    __tablename__ = "shop_stock"
    __table_args__ = (UniqueConstraint("shop_id", "item_id", name="uq_shop_stock_shop_item"),)

    shop_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shops.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"))
    price: Mapped[int] = mapped_column(Integer)
    currency_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("currencies.id", ondelete="CASCADE"))
    stock: Mapped[int | None] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer, default=0)


class TradeStatus(enum.StrEnum):
    pending = "pending"  # waiting for the other player
    accepted = "accepted"  # done: items and coins moved (see txn_id)
    declined = "declined"
    cancelled = "cancelled"  # withdrawn by the one who offered it


class Trade(IdMixin, Base):
    """An offer from one character to another. Nothing moves until the other side accepts."""

    __tablename__ = "trades"

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    from_character_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("characters.id", ondelete="CASCADE"), index=True)
    to_character_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("characters.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default=TradeStatus.pending.value, index=True)
    message: Mapped[str] = mapped_column(Text, default="")
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    txn_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("economy_txns.id", ondelete="SET NULL"))


class TradeLine(IdMixin, Base):
    """side 'give': from the offering character. side 'get': asked of the other one."""

    __tablename__ = "trade_lines"

    trade_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("trades.id", ondelete="CASCADE"), index=True)
    side: Mapped[str] = mapped_column(String(4))
    item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"))
    currency_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("currencies.id", ondelete="CASCADE"))
    quantity: Mapped[int] = mapped_column(Integer)
