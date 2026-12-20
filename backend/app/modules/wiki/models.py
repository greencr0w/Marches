import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, JSONType, TimestampMixin, utcnow


class PageType(enum.StrEnum):
    npc = "npc"
    place = "place"
    faction = "faction"
    item = "item"
    lore = "lore"
    folder = "folder"  # groups other pages; can still have text of its own
    timeline = "timeline"  # a dated list of in-world events (see WikiPage.events)


class PageVisibility(enum.StrEnum):
    draft = "draft"  # only its author sees it, until published
    dm = "dm"  # DMs and admins only
    players = "players"  # every campaign member (the DM-notes box stays hidden)
    known = "known"  # DMs, and players whose characters are in WikiPageKnowledge for it


class WikiPage(IdMixin, TimestampMixin, Base):
    __tablename__ = "wiki_pages"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("wiki_pages.id", ondelete="SET NULL"), index=True
    )
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    page_type: Mapped[str] = mapped_column(String(20), default=PageType.lore.value)
    title: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(60), default="")
    # Free-form facts shown in a sidebar box, e.g. {"Race": "Dwarf", "Faction": "Iron Guild"}.
    attributes: Mapped[dict[str, str]] = mapped_column(JSONType, default=dict)
    summary: Mapped[str] = mapped_column(String(500), default="")
    # Markdown. Links are stored by id ([[page:<uuid>]], [[character:<uuid>]]) so renames never break them.
    body: Mapped[str] = mapped_column(Text, default="")
    dm_notes: Mapped[str] = mapped_column(Text, default="")
    # Timeline pages: in-world events in reading order, each {"id", "date", "title", "text", "dm_only"}.
    # "date" is free text in the world's own calendar ("Spring, 1203 DR"), so the list order is the
    # order. "text" uses the same stored link tokens as the body. dm_only events never reach players.
    events: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, server_default="[]")
    visibility: Mapped[str] = mapped_column(String(10), default=PageVisibility.draft.value, index=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    # Last time something players can see changed (or the page became visible to them). DM-notes-only
    # edits don't move it, so catch-up views never hint at hidden changes.
    player_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


# Titles are what [[links]] are written with, so they must be unambiguous within a campaign.
Index("uq_wiki_pages_campaign_title", WikiPage.campaign_id, func.lower(WikiPage.title), unique=True)


class WikiLink(IdMixin, Base):
    """An outgoing link from a page: to another page, a character or a hex. Rebuilt on every save."""

    __tablename__ = "wiki_links"
    __table_args__ = (
        UniqueConstraint("page_id", "target_type", "target_id", name="uq_wiki_links_target"),
        Index("ix_wiki_links_target", "target_type", "target_id"),
    )

    page_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("wiki_pages.id", ondelete="CASCADE"), index=True)
    target_type: Mapped[str] = mapped_column(String(20))  # page | character | hex
    target_id: Mapped[uuid.UUID] = mapped_column()
    # True when only the DM-notes box links there: players never see such links, even as backlinks.
    dm_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class WikiRevision(IdMixin, Base):
    """A full snapshot of a page after each save. Never edited; restoring makes a new revision."""

    __tablename__ = "wiki_revisions"
    __table_args__ = (UniqueConstraint("page_id", "number", name="uq_wiki_revisions_page_number"),)

    page_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("wiki_pages.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    note: Mapped[str] = mapped_column(String(200), default="")
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)


class WikiPageKnowledge(Base):
    """A character who knows about a "known" page: what they found, heard or were told."""

    __tablename__ = "wiki_page_knowledge"

    page_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("wiki_pages.id", ondelete="CASCADE"), primary_key=True)
    character_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("characters.id", ondelete="CASCADE"), primary_key=True,
                                                    index=True)


class WikiTemplate(IdMixin, TimestampMixin, Base):
    """A starting point for new pages: type, sidebar facts to fill in, and skeleton text. Text is
    kept as the editor shows it ([[Title]] links), since it is only ever copied into the editor."""

    __tablename__ = "wiki_templates"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    page_type: Mapped[str] = mapped_column(String(20), default=PageType.lore.value)
    category: Mapped[str] = mapped_column(String(60), default="")
    # Facts to fill in, with optional starting values: {"Race": "", "Faction": ""}
    attributes: Mapped[dict[str, str]] = mapped_column(JSONType, default=dict)
    summary: Mapped[str] = mapped_column(String(500), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    dm_notes: Mapped[str] = mapped_column(Text, default="")
