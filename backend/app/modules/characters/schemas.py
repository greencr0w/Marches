import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

StatusT = Literal["pending", "rejected", "active", "retired", "deceased", "missing"]
SectionT = Literal["abilities", "combat", "skills", "coin", "magic_items", "spells", "feats", "biography", "inventory"]


def _check_url(v: str) -> str:
    v = v.strip()
    if v and not v.startswith("https://"):
        raise ValueError("Sheet links must start with https://")
    return v


class CharacterIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    ancestry: str = Field(default="", max_length=80)
    char_class: str = Field(default="", max_length=120)
    background: str = Field(default="", max_length=80)
    biography: str = Field(default="", max_length=20_000)
    sheet_url: str = Field(default="", max_length=500)
    portrait_id: uuid.UUID | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    # A sheet read with POST /campaigns/{id}/sheet-imports, to attach to the new character.
    import_id: uuid.UUID | None = None
    # DMs only:
    is_placeholder: bool = False
    owner_id: uuid.UUID | None = None

    _url = field_validator("sheet_url")(_check_url)


class CharacterPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    ancestry: str | None = Field(default=None, max_length=80)
    char_class: str | None = Field(default=None, max_length=120)
    background: str | None = Field(default=None, max_length=80)
    biography: str | None = Field(default=None, max_length=20_000)
    sheet_url: str | None = Field(default=None, max_length=500)
    portrait_id: uuid.UUID | None = None
    attributes: dict[str, Any] | None = None
    # Sections other players can't see. DMs always see everything.
    hidden_sections: list[SectionT] | None = Field(default=None, max_length=10)
    # DMs only:
    owner_id: uuid.UUID | None = None
    starting_xp: int | None = Field(default=None, ge=0, le=10_000_000)
    starting_gold: int | None = Field(default=None, ge=0, le=10_000_000)

    @field_validator("sheet_url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        return None if v is None else _check_url(v)


class ReviewIn(BaseModel):
    decision: Literal["approve", "reject"]
    note: str = Field(default="", max_length=5000)
    starting_xp: int | None = Field(default=None, ge=0, le=10_000_000)
    starting_gold: int | None = Field(default=None, ge=0, le=10_000_000)


class StatusIn(BaseModel):
    status: Literal["active", "retired", "deceased", "missing"]
    note: str = Field(default="", max_length=2000)


class CharacterOut(BaseModel):
    id: uuid.UUID
    campaign_id: uuid.UUID
    owner_id: uuid.UUID | None
    owner_name: str | None
    name: str
    ancestry: str
    char_class: str
    background: str
    biography: str
    sheet_url: str
    portrait_id: uuid.UUID | None
    status: StatusT
    is_placeholder: bool
    starting_xp: int
    starting_gold: int
    xp: int
    level: int
    balances: dict[str, int] | None  # owner and DMs only
    attributes: dict[str, Any]
    sheet_provider: str
    sheet_synced_at: datetime | None
    # Imported sheet data, without the sections the owner hid unless the viewer is the owner or a DM.
    sheet: dict[str, Any] | None
    hidden_sections: list[str]  # owner and DMs only; empty for everyone else
    sheet_report: dict[str, Any] | None  # owner and DMs only
    sheet_review: dict[str, Any] | None  # sheet changes waiting for a DM; owner and DMs only
    review_note: str
    approved_at: datetime | None
    created_at: datetime
    can_edit: bool
    can_review: bool
    # Where the character is staying between adventures. The hub's name only if the viewer knows the hub.
    location_hub_id: uuid.UUID | None = None
    location_hub_name: str | None = None


class LocationIn(BaseModel):
    hub_id: uuid.UUID | None


class AttributeDefIn(BaseModel):
    key: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_]+$")
    label: str = Field(min_length=1, max_length=80)
    kind: Literal["text", "number", "select", "boolean"] = "text"
    options: list[str] = Field(default_factory=list, max_length=50)
    required: bool = False
    player_editable: bool = True
    position: int = 0


class AttributeDefPatch(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=80)
    options: list[str] | None = Field(default=None, max_length=50)
    required: bool | None = None
    player_editable: bool | None = None
    position: int | None = None


class AttributeDefOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    key: str
    label: str
    kind: str
    options: list[str]
    required: bool
    player_editable: bool
    position: int
