import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

KindT = Literal["recollection", "official", "dm_private"]
StatusT = Literal["draft", "submitted", "approved", "rejected"]


class EntryIn(BaseModel):
    kind: KindT = "recollection"
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=100_000)
    session_date: date | None = None
    submit: bool = True  # False keeps it as a private draft
    hex_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    adventure_id: uuid.UUID | None = None  # the session this entry is about


class EntryPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    body: str | None = Field(default=None, max_length=100_000)
    session_date: date | None = None
    hex_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    adventure_id: uuid.UUID | None = None


class ReviewIn(BaseModel):
    decision: Literal["approve", "reject"]
    note: str = Field(default="", max_length=5000)


class EntryOut(BaseModel):
    id: uuid.UUID
    campaign_id: uuid.UUID
    kind: KindT
    status: StatusT
    title: str
    body: str
    session_date: date | None
    author_id: uuid.UUID | None
    author_name: str | None
    review_note: str
    reviewed_by_id: uuid.UUID | None
    reviewed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    hex_ids: list[uuid.UUID]
    adventure_id: uuid.UUID | None
    adventure_title: str | None
    can_edit: bool
    can_review: bool
