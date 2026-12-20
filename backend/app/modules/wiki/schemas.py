import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

PageTypeT = Literal["npc", "place", "faction", "item", "lore", "folder", "timeline"]
VisibilityT = Literal["draft", "dm", "players", "known"]


def _clean_attrs(v: dict[str, str] | None) -> dict[str, str] | None:
    if v is None:
        return None
    if len(v) > 30:
        raise ValueError("At most 30 attributes")
    out = {}
    for k, val in v.items():
        k, val = k.strip(), str(val).strip()
        if not k:
            continue
        if len(k) > 60 or len(val) > 500:
            raise ValueError("Attribute names are at most 60 characters, values at most 500")
        out[k] = val
    return out


def _clean_title(v: str | None) -> str | None:
    if v is None:
        return None
    v = " ".join(v.split())
    if not v or any(c in v for c in "[]|@#"):
        raise ValueError("Titles can't be blank or contain [ ] | @ or #")
    return v


class EventIn(BaseModel):
    """One event on a timeline page. Leave id out for a new event."""

    id: uuid.UUID | None = None
    date: str = Field(default="", max_length=80)
    # Optional exact date in the world calendar (a day number); the text date is shown if it's empty.
    day: int | None = Field(default=None, ge=0)
    title: str = Field(min_length=1, max_length=160)
    text: str = Field(default="", max_length=5_000)
    dm_only: bool = False

    @field_validator("date", "title")
    @classmethod
    def _one_line(cls, v: str) -> str:
        return " ".join(v.split())


class EventOut(BaseModel):
    id: uuid.UUID
    date: str
    day: int | None = None
    day_label: str | None = None
    title: str
    text: str  # with id tokens; render with the page's refs
    edit_text: str | None  # DMs only
    dm_only: bool


class PageIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    page_type: PageTypeT = "lore"
    category: str = Field(default="", max_length=60)
    attributes: dict[str, str] = Field(default_factory=dict)
    summary: str = Field(default="", max_length=500)
    body: str = Field(default="", max_length=200_000)
    dm_notes: str = Field(default="", max_length=100_000)
    visibility: VisibilityT = "draft"
    parent_id: uuid.UUID | None = None
    hex_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    events: list[EventIn] = Field(default_factory=list, max_length=500)
    # Characters who know about a "known" page.
    known_by: list[uuid.UUID] = Field(default_factory=list, max_length=200)

    _attrs = field_validator("attributes")(_clean_attrs)
    _title = field_validator("title")(_clean_title)


class PagePatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    page_type: PageTypeT | None = None
    category: str | None = Field(default=None, max_length=60)
    attributes: dict[str, str] | None = None
    summary: str | None = Field(default=None, max_length=500)
    body: str | None = Field(default=None, max_length=200_000)
    dm_notes: str | None = Field(default=None, max_length=100_000)
    visibility: VisibilityT | None = None
    parent_id: uuid.UUID | None = None
    hex_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)
    events: list[EventIn] | None = Field(default=None, max_length=500)
    known_by: list[uuid.UUID] | None = Field(default=None, max_length=200)
    # The revision the editor started from; a mismatch means someone else saved in between.
    base_revision: int | None = None
    note: str = Field(default="", max_length=200)

    _attrs = field_validator("attributes")(_clean_attrs)
    _title = field_validator("title")(_clean_title)


class Ref(BaseModel):
    """What a link token in a body points to, as far as the reader may know."""

    type: Literal["page", "character", "hex"]
    id: uuid.UUID
    name: str


class PageSummary(BaseModel):
    id: uuid.UUID
    title: str
    page_type: PageTypeT
    category: str
    summary: str
    visibility: VisibilityT
    parent_id: uuid.UUID | None
    updated_at: datetime


class PageOut(PageSummary):
    campaign_id: uuid.UUID
    attributes: dict[str, str]
    body: str  # with id tokens; render with refs
    edit_body: str | None  # DMs only: tokens turned back into [[Current Title]] for the editor
    dm_notes: str | None  # None for players
    edit_dm_notes: str | None
    hex_ids: list[uuid.UUID]
    events: list[EventOut]  # timeline pages; DM-only events are left out for players
    refs: list[Ref]
    backlinks: list[PageSummary]
    children: list[PageSummary]
    revision: int
    author_name: str | None
    updated_by_name: str | None
    created_at: datetime
    unresolved: list[str]  # [[Titles]] that match no page yet (DMs only)
    can_edit: bool
    # "known" pages: who knows. DMs get everyone; players only their own characters.
    known_by: list[uuid.UUID] = []
    known_by_names: list[str] = []


class RevisionSummary(BaseModel):
    number: int
    author_name: str | None
    created_at: datetime
    note: str
    title: str


class RevisionOut(RevisionSummary):
    snapshot: dict


class GraphOut(BaseModel):
    nodes: list[PageSummary]
    edges: list[tuple[uuid.UUID, uuid.UUID]]
