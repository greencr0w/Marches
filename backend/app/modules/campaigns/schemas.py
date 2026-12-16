import uuid
from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.campaigns.models import Role
from app.modules.characters import dice


class CampaignIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=5000)
    ruleset_key: str = "dnd5e_2014"


class CampaignPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=5000)
    archived: bool | None = None
    timezone: str | None = Field(default=None, max_length=64)
    char_auto_approve: bool | None = None
    char_limit_per_player: int | None = Field(default=None, ge=0, le=50)
    default_starting_xp: int | None = Field(default=None, ge=0, le=10_000_000)
    default_starting_gold: int | None = Field(default=None, ge=0, le=10_000_000)
    progression: Literal["xp", "milestone"] | None = None
    signup_requires_approval: bool | None = None
    waitlist_policy: Literal["fifo", "fewest_recent"] | None = None
    player_proposals: bool | None = None
    stat_roll_formula: str | None = Field(default=None, max_length=40)
    hp_rolls: bool | None = None

    @field_validator("stat_roll_formula")
    @classmethod
    def _formula(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return "" if v is not None else None
        return str(dice.parse(v))

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        if v is not None:
            try:
                ZoneInfo(v)
            except (ZoneInfoNotFoundError, ValueError):
                raise ValueError("Unknown time zone") from None
        return v


class CampaignOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    ruleset_key: str
    archived: bool
    my_role: Role
    join_code: str | None = None  # admins only
    timezone: str
    char_auto_approve: bool
    char_limit_per_player: int
    default_starting_xp: int
    default_starting_gold: int
    progression: str
    signup_requires_approval: bool
    waitlist_policy: str
    player_proposals: bool
    stat_roll_formula: str
    hp_rolls: bool


class JoinIn(BaseModel):
    code: str = Field(min_length=4, max_length=32)


class MemberOut(BaseModel):
    user_id: uuid.UUID
    display_name: str
    username: str
    avatar_url: str | None
    role: Role


class MemberPatch(BaseModel):
    role: Role


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    actor_id: uuid.UUID | None
    action: str
    target_type: str | None
    target_id: str | None
    data: dict[str, Any]
