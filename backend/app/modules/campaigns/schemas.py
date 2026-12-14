import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.modules.campaigns.models import Role


class CampaignIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=5000)
    ruleset_key: str = "dnd5e_2014"


class CampaignPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=5000)
    archived: bool | None = None


class CampaignOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    ruleset_key: str
    archived: bool
    my_role: Role
    join_code: str | None = None  # admins only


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
