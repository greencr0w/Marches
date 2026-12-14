import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class CurrencyIn(BaseModel):
    key: str = Field(min_length=1, max_length=20, pattern=r"^[a-z0-9_]+$")
    name: str = Field(min_length=1, max_length=60)
    transferable: bool = True
    reset_period: Literal["none", "weekly", "monthly"] = "none"
    reset_to: int = Field(default=0, ge=0, le=1_000_000)
    position: int = 10


class CurrencyPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    transferable: bool | None = None
    reset_period: Literal["none", "weekly", "monthly"] | None = None
    reset_to: int | None = Field(default=None, ge=0, le=1_000_000)
    position: int | None = None


class CurrencyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    key: str
    name: str
    system: bool
    transferable: bool
    reset_period: str
    reset_to: int
    last_reset_at: datetime | None


class EntryOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    character_id: uuid.UUID
    character_name: str
    currency: str
    amount: int
    kind: str
    reason: str
    author_name: str | None
    adventure_id: uuid.UUID | None
    adventure_title: str | None
    corrects_id: uuid.UUID | None
    corrected: bool
    economy: bool = False  # part of an item hand-out, purchase or trade: reversed from the inventory


class LedgerOut(BaseModel):
    balances: dict[str, int]
    entries: list[EntryOut]


Amounts = dict[str, Annotated[int, Field(ge=-1_000_000, le=1_000_000)]]  # currency key -> amount


class RewardsIn(BaseModel):
    everyone: Amounts = Field(default_factory=dict)
    per_character: dict[uuid.UUID, Amounts] = Field(default_factory=dict)
    reason: str = Field(default="", max_length=500)


class AdjustIn(BaseModel):
    currency: str
    amount: int = Field(ge=-10_000_000, le=10_000_000)
    reason: str = Field(min_length=1, max_length=500)


class CorrectIn(BaseModel):
    new_amount: int = Field(ge=-10_000_000, le=10_000_000)  # 0 = cancel the entry entirely
    reason: str = Field(min_length=1, max_length=500)


class TransferIn(BaseModel):
    to_character_id: uuid.UUID
    currency: str
    amount: int = Field(gt=0, le=10_000_000)
    note: str = Field(default="", max_length=500)


class BalanceRow(BaseModel):
    character_id: uuid.UUID
    character_name: str
    owner_name: str | None
    level: int
    balances: dict[str, int]
