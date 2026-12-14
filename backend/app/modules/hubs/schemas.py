import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class HubIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    summary: str = Field(default="", max_length=20_000)
    dm_notes: str = Field(default="", max_length=20_000)
    hex_id: uuid.UUID | None = None
    image_id: uuid.UUID | None = None
    discover_with_hex: bool = True
    discovered: bool = False
    dm_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)  # admins only; default = creator


class HubPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    summary: str | None = Field(default=None, max_length=20_000)
    dm_notes: str | None = Field(default=None, max_length=20_000)
    hex_id: uuid.UUID | None = None
    image_id: uuid.UUID | None = None
    discover_with_hex: bool | None = None


class HubDMsIn(BaseModel):
    user_ids: list[uuid.UUID] = Field(max_length=20)


class DiscoveryIn(BaseModel):
    discovered: bool


class HubDMOut(BaseModel):
    user_id: uuid.UUID
    name: str


class HubOut(BaseModel):
    id: uuid.UUID
    campaign_id: uuid.UUID
    name: str
    summary: str
    image_id: uuid.UUID | None
    hex_id: uuid.UUID | None
    hex_label: str | None
    map_id: uuid.UUID | None
    discovered: bool
    discovered_at: datetime | None
    dms: list[HubDMOut]
    open_adventures: int  # open adventures this viewer can see
    known_leads: int
    # DM fields (blank for players)
    dm_notes: str = ""
    discover_with_hex: bool = True
    can_manage: bool = False


class LeadIn(BaseModel):
    kind: Literal["quest", "rumour"]
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(default="", max_length=20_000)
    dm_notes: str = Field(default="", max_length=20_000)
    hub_id: uuid.UUID | None = None
    known: bool = False


class LeadPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    body: str | None = Field(default=None, max_length=20_000)
    dm_notes: str | None = Field(default=None, max_length=20_000)
    hub_id: uuid.UUID | None = None
    known: bool | None = None
    status: Literal["open", "completed", "failed"] | None = None


class LeadOut(BaseModel):
    id: uuid.UUID
    campaign_id: uuid.UUID
    hub_id: uuid.UUID | None
    hub_name: str | None
    kind: str
    title: str
    body: str
    status: str
    known: bool
    known_at: datetime | None
    dm_notes: str = ""
    can_manage: bool = False
