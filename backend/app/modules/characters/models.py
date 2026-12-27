import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, JSONType, TimestampMixin, utcnow


class CharacterStatus(enum.StrEnum):
    pending = "pending"  # awaiting DM approval
    rejected = "rejected"  # returned to the player to fix
    active = "active"
    retired = "retired"
    deceased = "deceased"
    missing = "missing"


# Parts of a character a player can hide from other players, and the sheet keys each one covers.
HIDEABLE: dict[str, tuple[str, ...]] = {
    "abilities": ("abilities",),
    "combat": ("ac", "ac_estimated", "hp_max", "speed", "initiative"),
    "skills": ("proficiency_bonus", "saves", "save_proficient", "skills", "skill_prof", "passives", "senses",
               "languages", "proficiencies"),
    "coin": ("currencies",),
    "magic_items": ("magic_items", "item_count", "gear"),  # all the gear on the sheet, magic or not
    "spells": ("spells", "spell_slots", "pact_slots"),
    "feats": ("feats", "features"),
    "biography": (),  # the character's biography text, not part of the sheet
    "inventory": (),  # what the character carries in Marches (items from DMs, shops and trades)
}

# Statuses that count toward the per-player character limit.
COUNTS_TOWARD_LIMIT = (CharacterStatus.pending.value, CharacterStatus.active.value, CharacterStatus.missing.value)
# Statuses visible to every campaign member (the rest only to the owner and DMs).
PUBLIC_STATUSES = (
    CharacterStatus.active.value, CharacterStatus.retired.value,
    CharacterStatus.deceased.value, CharacterStatus.missing.value,
)


class Character(IdMixin, TimestampMixin, Base):
    __tablename__ = "characters"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    ancestry: Mapped[str] = mapped_column(String(80), default="")
    char_class: Mapped[str] = mapped_column(String(120), default="")  # e.g. "Fighter 3 / Rogue 1"
    background: Mapped[str] = mapped_column(String(80), default="")
    biography: Mapped[str] = mapped_column(Text, default="")
    sheet_url: Mapped[str] = mapped_column(String(500), default="")  # D&D Beyond or any sheet
    portrait_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("media_files.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), default=CharacterStatus.pending.value, index=True)
    # Created by a DM to stand in for a player who hasn't made their character yet, or a guest.
    is_placeholder: Mapped[bool] = mapped_column(Boolean, default=False)
    # Fixed at approval. Later XP and money come from the rewards ledger.
    starting_xp: Mapped[int] = mapped_column(Integer, default=0)
    starting_gold: Mapped[int] = mapped_column(Integer, default=0)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)  # campaign-defined fields
    # Ruleset-specific. An imported sheet lives under "sheet" (a SheetSnapshot).
    system_data: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    # Where the sheet data came from, e.g. "dndbeyond" + its character id. Empty for hand-made sheets.
    sheet_provider: Mapped[str] = mapped_column(String(30), default="", server_default="")
    sheet_external_id: Mapped[str | None] = mapped_column(String(40))
    sheet_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Parts the owner keeps from other players (see HIDEABLE). DMs always see everything.
    hidden_sections: Mapped[list[str]] = mapped_column(JSONType, default=list, server_default="[]")
    review_note: Mapped[str] = mapped_column(Text, default="")
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Forum thread in the campaign's character channel, for approval talk (set by the Discord bot).
    discord_thread_id: Mapped[str | None] = mapped_column(String(32))
    status_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The hub the character is staying in between adventures (where they ended their last session).
    # Downtime with a hub's tradesmen needs the character to be there.
    location_hub_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("hubs.id", ondelete="SET NULL"))


Index("ix_characters_sheet_source", Character.campaign_id, Character.sheet_provider, Character.sheet_external_id)


class SheetImportStatus(enum.StrEnum):
    preview = "preview"  # read and shown to the player, not used yet
    applied = "applied"  # used to create or refresh a character
    review = "review"  # a refresh with changes waiting for a DM (level, class, new magic items...)
    rejected = "rejected"  # a DM turned those changes down
    superseded = "superseded"  # a newer refresh replaced this one before it was reviewed
    failed = "failed"


class CharacterSheetImport(IdMixin, TimestampMixin, Base):
    """One read of an outside character sheet. Keeps the parsed snapshot and the DM's report, never
    the raw response (about half a megabyte, and it names the owner's other campaigns)."""

    __tablename__ = "character_sheet_imports"

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    character_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("characters.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    provider: Mapped[str] = mapped_column(String(30))
    method: Mapped[str] = mapped_column(String(10))  # link, paste
    external_id: Mapped[str] = mapped_column(String(40), default="")
    status: Mapped[str] = mapped_column(String(10), default=SheetImportStatus.preview.value)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    report: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")


class AttributeKind(enum.StrEnum):
    text = "text"
    number = "number"
    select = "select"
    boolean = "boolean"


class CharacterAttributeDef(IdMixin, TimestampMixin, Base):
    """An admin-defined character field, e.g. "Faction" (select) or "Downtime days" (number)."""

    __tablename__ = "character_attribute_defs"
    __table_args__ = (UniqueConstraint("campaign_id", "key", name="uq_character_attribute_defs_campaign_key"),)

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(40))
    label: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(10), default=AttributeKind.text.value)
    options: Mapped[list[str]] = mapped_column(JSONType, default=list)
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    player_editable: Mapped[bool] = mapped_column(Boolean, default=True)
    position: Mapped[int] = mapped_column(Integer, default=0)


class RollKind(enum.StrEnum):
    stats = "stats"  # ability scores, rolled once per character
    hp = "hp"  # hit points for one level, rolled once per level from level 2


class CharacterRoll(IdMixin, Base):
    """A roll made in Marches, so the table can trust it. Never edited: a DM can void one, which lets
    the player roll again, and the voided roll stays on record."""

    __tablename__ = "character_rolls"
    __table_args__ = (
        Index("uq_character_rolls_live", "character_id", "kind", "level", unique=True,
              postgresql_where=text("voided_at IS NULL")),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    character_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("characters.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    kind: Mapped[str] = mapped_column(String(10))
    level: Mapped[int] = mapped_column(Integer, default=0)  # 0 for stats
    formula: Mapped[str] = mapped_column(String(40))
    # stats: {"sets": [{"dice": [6, 5, 4, 2], "kept": [6, 5, 4], "total": 15}, ...]}
    # hp: {"class": "Fighter", "die": 10, "roll": 7, "bonus": 2}
    detail: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    total: Mapped[int] = mapped_column(Integer)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voided_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    void_reason: Mapped[str] = mapped_column(String(300), default="")
