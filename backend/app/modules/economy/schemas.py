import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

Qty = Annotated[int, Field(ge=1, le=100_000)]
Coins = dict[str, Annotated[int, Field(ge=1, le=10_000_000)]]  # currency key -> positive amount


class ItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    category: str = Field(default="gear", max_length=40)
    rarity: str = Field(default="", max_length=20)
    description: str = Field(default="", max_length=20_000)
    value: int = Field(default=0, ge=0, le=100_000_000)
    value_currency: str = "gp"
    attunement: bool = False
    consumable: bool = False
    dm_only: bool = False


class ItemPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    category: str | None = Field(default=None, max_length=40)
    rarity: str | None = Field(default=None, max_length=20)
    description: str | None = Field(default=None, max_length=20_000)
    value: int | None = Field(default=None, ge=0, le=100_000_000)
    value_currency: str | None = None
    attunement: bool | None = None
    consumable: bool | None = None
    dm_only: bool | None = None
    archived: bool | None = None


class ItemOut(BaseModel):
    id: uuid.UUID
    name: str
    category: str
    rarity: str
    description: str
    value: int
    value_currency: str
    attunement: bool
    consumable: bool
    dm_only: bool
    archived: bool


class ItemQty(BaseModel):
    item_id: uuid.UUID
    quantity: Qty


class GrantIn(BaseModel):
    """DM hands a character items and/or currency, e.g. treasure from a session."""

    items: list[ItemQty] = Field(default_factory=list, max_length=100)
    currencies: Coins = Field(default_factory=dict)
    reason: str = Field(min_length=1, max_length=500)
    adventure_id: uuid.UUID | None = None
    loot: bool = False  # from a loot table: posted to the rewards channel
    request_id: uuid.UUID | None = None


class RemoveIn(BaseModel):
    item_id: uuid.UUID
    quantity: Qty = 1
    # used / discarded: the player's own call. removed: a DM taking it away.
    how: Literal["used", "discarded", "removed"] = "used"
    reason: str = Field(default="", max_length=500)
    request_id: uuid.UUID | None = None


class ReverseIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class HoldingOut(BaseModel):
    item: ItemOut
    quantity: int


class InvEntryOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    item_id: uuid.UUID
    item_name: str
    quantity: int
    kind: str
    reason: str
    author_name: str | None


class TxnOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    kind: str
    summary: str
    author_name: str | None
    character_id: uuid.UUID | None
    adventure_id: uuid.UUID | None
    reversed: bool
    reverses_id: uuid.UUID | None
    items: list[InvEntryOut]
    money: dict[str, int]  # currency key -> net amount, for the character this list is about


class InventoryOut(BaseModel):
    holdings: list[HoldingOut]
    history: list[TxnOut]


class LootLineIn(BaseModel):
    item_id: uuid.UUID | None = None
    currency: str | None = None
    min_qty: int = Field(default=1, ge=0, le=1_000_000)
    max_qty: int = Field(default=1, ge=0, le=1_000_000)
    weight: int = Field(default=1, ge=0, le=10_000)
    always: bool = False

    @model_validator(mode="after")
    def one_thing(self):
        if (self.item_id is None) == (self.currency is None):
            raise ValueError("Each line is either an item or a currency")
        if self.max_qty < self.min_qty:
            raise ValueError("max_qty must be at least min_qty")
        return self


class LootTableIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=5000)
    rolls: int = Field(default=1, ge=0, le=50)
    lines: list[LootLineIn] = Field(default_factory=list, max_length=200)


class LootLineOut(LootLineIn):
    id: uuid.UUID
    item_name: str | None = None


class LootTableOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    rolls: int
    lines: list[LootLineOut]


class RollOut(BaseModel):
    """A suggestion: nothing is written until the DM grants it to someone."""

    items: list[ItemQty]
    currencies: dict[str, int]
