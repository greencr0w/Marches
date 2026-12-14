"""Queueing work for the Discord bot. Kept free of feature imports so any module can use it."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.campaigns.models import Campaign
from app.modules.discord.models import DiscordOutbox


def cfg(c: Campaign | None) -> dict:
    return (c.discord or {}) if c else {}


def enqueue(db: Session, campaign_id: uuid.UUID, kind: str, ref_id: uuid.UUID | None = None,
            payload: dict | None = None) -> None:
    """Queue work for the bot if this campaign is connected to a Discord server."""
    if not cfg(db.get(Campaign, campaign_id)).get("guild_id"):
        return
    if payload is None:
        # Rendered at fetch time from current data, so one pending row per thing is enough.
        for obj in db.new:
            if isinstance(obj, DiscordOutbox) and obj.kind == kind and obj.ref_id == ref_id:
                return
        pending = db.scalar(select(DiscordOutbox.id).where(
            DiscordOutbox.kind == kind, DiscordOutbox.ref_id == ref_id, DiscordOutbox.done_at.is_(None),
            DiscordOutbox.fetched_at.is_(None),  # once the bot has it, a later change needs a new row
            DiscordOutbox.campaign_id == campaign_id,
        ).limit(1))
        if pending:
            return
    db.add(DiscordOutbox(campaign_id=campaign_id, kind=kind, ref_id=ref_id, payload=payload or {}))


def post(db: Session, campaign_id: uuid.UUID, channel_key: str, content: str) -> None:
    """Post a message to one of the campaign's configured channels (rewards_channel_id, ...)."""
    channel = cfg(db.get(Campaign, campaign_id)).get(channel_key)
    if channel:
        enqueue(db, campaign_id, "post", payload={"channel_id": channel, "content": content[:1900]})
