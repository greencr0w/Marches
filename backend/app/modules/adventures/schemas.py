import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

LocalDT = str  # "YYYY-MM-DDTHH:MM" in the campaign's time zone


def _https(v: str) -> str:
    v = v.strip()
    if v and not v.startswith("https://"):
        raise ValueError("Links must start with https://")
    return v


class PrereqIn(BaseModel):
    kind: Literal["hex", "hub", "rumour", "quest", "quest_done"]
    id: uuid.UUID


class PrereqOut(BaseModel):
    kind: str
    id: uuid.UUID
    label: str
    met: bool


class RepRequirement(BaseModel):
    faction_id: uuid.UUID
    min: int = Field(ge=-1000, le=1000)


class RepRequirementOut(RepRequirement):
    label: str  # "Friendly with the Lantern Guild"; hidden factions read "someone's favour" for players


class AdventureIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    summary: str = Field(default="", max_length=20_000)
    starts_at_local: LocalDT | None = None
    duration_minutes: int = Field(default=240, ge=15, le=24 * 60)
    min_players: int = Field(default=3, ge=1, le=50)
    max_players: int = Field(default=5, ge=1, le=50)
    level_min: int = Field(default=1, ge=1, le=30)
    level_max: int = Field(default=20, ge=1, le=30)
    start_hex_id: uuid.UUID | None = None
    destination: str = Field(default="", max_length=160)
    vtt_url: str = Field(default="", max_length=500)
    tags: list[str] = Field(default_factory=list, max_length=20)
    content_notes: list[str] = Field(default_factory=list, max_length=30)
    rep_requirements: list[RepRequirement] = Field(default_factory=list, max_length=10)
    attributes: dict[str, Any] = Field(default_factory=dict, max_length=50)  # typed campaign fields
    signup_mode: Literal["auto", "approval"] | None = None  # None = campaign default
    dm_id: uuid.UUID | None = None  # admins may assign another DM
    # Publishing: "draft" keeps it hidden, "now" opens signups, "schedule" opens at publish_at_local.
    publish: Literal["draft", "now", "schedule"] = "draft"
    publish_at_local: LocalDT | None = None
    # Gating: hidden from players until the hub is discovered and prerequisites are met.
    hub_id: uuid.UUID | None = None
    prerequisites: list[PrereqIn] = Field(default_factory=list, max_length=20)
    gate_override: bool = False  # show to players even while gated

    _vtt = field_validator("vtt_url")(_https)

    @field_validator("tags", "content_notes")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        return sorted({t.strip()[:40] for t in v if t.strip()})

    @model_validator(mode="after")
    def _check(self):
        if self.min_players > self.max_players:
            raise ValueError("Minimum players can't exceed the maximum")
        if self.level_min > self.level_max:
            raise ValueError("Minimum level can't exceed the maximum")
        if self.publish == "schedule" and not self.publish_at_local:
            raise ValueError("Choose when to publish")
        return self


class AdventurePatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    summary: str | None = Field(default=None, max_length=20_000)
    starts_at_local: LocalDT | None = None
    duration_minutes: int | None = Field(default=None, ge=15, le=24 * 60)
    min_players: int | None = Field(default=None, ge=1, le=50)
    max_players: int | None = Field(default=None, ge=1, le=50)
    level_min: int | None = Field(default=None, ge=1, le=30)
    level_max: int | None = Field(default=None, ge=1, le=30)
    start_hex_id: uuid.UUID | None = None
    destination: str | None = Field(default=None, max_length=160)
    vtt_url: str | None = Field(default=None, max_length=500)
    tags: list[str] | None = Field(default=None, max_length=20)
    content_notes: list[str] | None = Field(default=None, max_length=30)
    rep_requirements: list[RepRequirement] | None = Field(default=None, max_length=10)
    world_day: int | None = Field(default=None, ge=0)
    attributes: dict[str, Any] | None = Field(default=None, max_length=50)  # merged; null/"" clears a field
    signup_mode: Literal["auto", "approval"] | None = None
    dm_id: uuid.UUID | None = None
    hub_id: uuid.UUID | None = None
    prerequisites: list[PrereqIn] | None = Field(default=None, max_length=20)
    gate_override: bool | None = None

    @field_validator("vtt_url")
    @classmethod
    def _vtt(cls, v: str | None) -> str | None:
        return None if v is None else _https(v)

    @field_validator("tags", "content_notes")
    @classmethod
    def _tags(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else sorted({t.strip()[:40] for t in v if t.strip()})


class PublishIn(BaseModel):
    at_local: LocalDT | None = None  # None = now


class CancelIn(BaseModel):
    reason: str = Field(default="", max_length=2000)


class CompleteIn(BaseModel):
    # signup id -> attended / no_show. Confirmed signups not listed count as attended.
    attendance: dict[uuid.UUID, Literal["attended", "no_show"]] = Field(default_factory=dict)
    # How many in-world days the adventure took: moves the world's date on (manual-pace calendars).
    world_days: int = Field(default=0, ge=0, le=3650)


class LogIn(AdventureIn):
    """Record a session that already happened (e.g. before Marches existed)."""

    character_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)


class SignupIn(BaseModel):
    character_id: uuid.UUID
    note: str = Field(default="", max_length=500)


class DecideIn(BaseModel):
    decision: Literal["approve", "reject"]


class Fairness(BaseModel):
    new_player: bool
    last_played: datetime | None
    sessions_30d: int


class SignupOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    user_name: str
    character_id: uuid.UUID
    character_name: str
    character_level: int
    portrait_id: uuid.UUID | None
    status: str
    note: str
    queued_at: datetime
    waitlist_position: int | None
    fairness: Fairness | None  # DMs only
    can_withdraw: bool
    can_decide: bool


class AdventureOut(BaseModel):
    id: uuid.UUID
    campaign_id: uuid.UUID
    dm_id: uuid.UUID | None
    dm_name: str | None
    title: str
    summary: str
    starts_at: datetime | None
    starts_at_local: LocalDT | None
    ends_at: datetime | None
    timezone: str
    duration_minutes: int
    min_players: int
    max_players: int
    level_min: int
    level_max: int
    start_hex_id: uuid.UUID | None
    start_hex_label: str | None
    destination: str
    vtt_url: str
    tags: list[str]
    attributes: dict[str, Any] = Field(default_factory=dict)  # DM-only fields left out for players
    status: str
    state: str  # draft, scheduled, open, full, completed, cancelled
    publish_at: datetime | None
    signup_mode: str
    cancelled_reason: str
    confirmed: int
    waitlisted: int
    pending: int
    my_signup: SignupOut | None
    signups: list[SignupOut] | None = None  # detail view only
    can_manage: bool
    hub_id: uuid.UUID | None = None
    hub_name: str | None = None
    # DMs only (empty for players): every gate, whether it is met, and whether players can see it.
    prerequisites: list[PrereqOut] = Field(default_factory=list)
    gate_override: bool = False
    visible_to_players: bool = True
    series_id: uuid.UUID | None = None
    content_notes: list[str] = []
    rep_requirements: list[RepRequirementOut] = []
    world_day: int | None = None
    world_date: str | None = None
    # Content notes that match one of the viewer's own lines (see safety).
    my_line_matches: list[str] = []


class AvailabilityIn(BaseModel):
    slots: list[int] = Field(max_length=168)

    @field_validator("slots")
    @classmethod
    def _slots(cls, v: list[int]) -> list[int]:
        if any(s < 0 or s > 167 for s in v):
            raise ValueError("Slots are 0-167")
        return sorted(set(v))


class AvailabilityOut(BaseModel):
    timezone: str
    mine: list[int]
    heatmap: list[int]  # 168 counts
    respondents: int


class AdventureAttributeDefIn(BaseModel):
    key: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_]+$")
    label: str = Field(min_length=1, max_length=80)
    kind: Literal["text", "number", "select", "boolean"] = "text"
    options: list[str] = Field(default_factory=list, max_length=50)
    min_value: int | None = None
    max_value: int | None = None
    required: bool = False
    dm_only: bool = False
    filterable: bool = True
    position: int = 0


class AdventureAttributeDefPatch(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=80)
    options: list[str] | None = Field(default=None, max_length=50)
    min_value: int | None = None
    max_value: int | None = None
    required: bool | None = None
    dm_only: bool | None = None
    filterable: bool | None = None
    position: int | None = None


class AdventureAttributeDefOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    key: str
    label: str
    kind: str
    options: list[str]
    min_value: int | None
    max_value: int | None
    required: bool
    dm_only: bool
    filterable: bool
    position: int
