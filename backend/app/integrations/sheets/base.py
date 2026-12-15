from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class SheetImportError(Exception):
    """A failure the player can act on. `code` is stable for the UI; `message` is shown as is."""

    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


class ClassLevel(BaseModel):
    name: str
    subclass: str = ""
    level: int = Field(ge=0, le=20)


class MagicItem(BaseModel):
    name: str
    rarity: str = ""
    attuned: bool = False
    equipped: bool = False
    homebrew: bool = False


class Spell(BaseModel):
    name: str
    level: int = Field(ge=0, le=9)


class HomebrewEntry(BaseModel):
    kind: str  # race, class, subclass, background, feat, item, spell
    name: str


class SheetSnapshot(BaseModel):
    """What Marches keeps from an outside sheet. Deliberately small: mechanical facts a DM checks,
    nothing about the sheet owner's account or their other campaigns."""

    provider: str
    external_id: str
    url: str
    fetched_at: datetime
    name: str
    ancestry: str = ""
    background: str = ""
    classes: list[ClassLevel] = Field(default_factory=list)
    level: int = 0
    xp: int = 0
    abilities: dict[str, int] = Field(default_factory=dict)  # str dex con int wis cha
    hp_max: int | None = None
    ac: int | None = None
    ac_estimated: bool = False
    speed: int | None = None
    currencies: dict[str, int] = Field(default_factory=dict)  # cp sp ep gp pp
    magic_items: list[MagicItem] = Field(default_factory=list)
    item_count: int = 0
    spells: list[Spell] = Field(default_factory=list)
    feats: list[str] = Field(default_factory=list)
    homebrew: list[HomebrewEntry] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @property
    def class_summary(self) -> str:
        parts = [f"{c.name}{' (' + c.subclass + ')' if c.subclass else ''} {c.level}" for c in self.classes]
        return " / ".join(parts)

    def gold_value(self) -> int:
        """Total coin in whole gold pieces."""
        c = self.currencies
        cp = c.get("cp", 0) + 10 * c.get("sp", 0) + 50 * c.get("ep", 0) + 100 * c.get("gp", 0) + 1000 * c.get("pp", 0)
        return cp // 100


class ParsedSheet(BaseModel):
    """A snapshot plus the parts that are offered to the player once and never stored with it."""

    snapshot: SheetSnapshot
    backstory: str = ""
    avatar_url: str = ""


class SheetProvider(ABC):
    key: str
    name: str

    @abstractmethod
    def parse_ref(self, ref: str) -> str:
        """Turn whatever the player pasted (a link, an id) into the provider's character id.
        Raises SheetImportError if it isn't one of ours."""

    @abstractmethod
    def fetch(self, external_id: str) -> dict[str, Any]:
        """Read the character from the provider. Raises SheetImportError on any failure."""

    @abstractmethod
    def parse(self, raw: dict[str, Any], fetched_at: datetime) -> ParsedSheet:
        """Normalise the provider's data. Tolerant: a section it can't read becomes a warning."""

    def portrait_allowed(self, url: str) -> bool:
        return False
