import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.hubs.outcomes import OutcomeOut


class ChronicleItem(BaseModel):
    id: uuid.UUID
    kind: Literal["recollection", "official"]
    title: str
    excerpt: str
    author_name: str | None
    session_date: date | None
    adventure_id: uuid.UUID | None
    at: datetime


class PartyMember(BaseModel):
    character_id: uuid.UUID
    name: str
    player_name: str | None


class RewardLine(BaseModel):
    character_id: uuid.UUID
    character_name: str
    currency: str
    amount: int


class SessionItem(BaseModel):
    id: uuid.UUID
    title: str
    summary: str
    dm_name: str | None
    starts_at: datetime | None
    completed_at: datetime | None
    party: list[PartyMember]
    recap_ids: list[uuid.UUID]
    world_date: str | None = None  # in the campaign's world calendar


class SessionSummary(SessionItem):
    recaps: list[ChronicleItem]
    rewards: list[RewardLine]  # players: only their own characters; DMs: everyone
    hexes_revealed: list["HexItem"]
    start_hex: "HexItem | None"
    # What the DM recorded this session changed (hexes, hubs, quests, rumours, NPCs met).
    world: list[OutcomeOut] = Field(default_factory=list)


class HexItem(BaseModel):
    id: uuid.UUID
    map_id: uuid.UUID
    map_name: str
    q: int
    r: int
    label: str
    revealed_at: datetime | None


class WikiItem(BaseModel):
    id: uuid.UUID
    title: str
    page_type: str
    summary: str
    is_new: bool
    at: datetime


class AdventureItem(BaseModel):
    id: uuid.UUID
    title: str
    starts_at: datetime | None
    published_at: datetime | None


class Digest(BaseModel):
    since: datetime
    until: datetime
    scope: Literal["campaign", "character", "region"]
    scope_label: str
    sessions: list[SessionItem]
    chronicle: list[ChronicleItem]
    hexes: list[HexItem]
    hexes_total: int
    wiki: list[WikiItem]
    adventures: list[AdventureItem]
    rewards: list[RewardLine]
    empty: bool


class TimelineDay(BaseModel):
    day: date
    sessions: list[SessionItem]
    chronicle: list[ChronicleItem]


class Timeline(BaseModel):
    days: list[TimelineDay]
    next_before: date | None


SessionSummary.model_rebuild()
