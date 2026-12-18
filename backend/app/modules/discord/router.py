"""Discord: campaign settings (admins), personal preferences, and the bot's own API.

The bot authenticates with "Authorization: Bot <BOT_API_TOKEN>". With an X-Discord-User header it
acts as that Marches user through the normal endpoints (see core/deps.py for what it may do);
without one it can only use the /bot endpoints below.
"""

import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.audit import audit
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, get_membership, require
from app.core.events import publish_user
from app.core.heartbeat import beat
from app.core.security import bot_token_ok
from app.modules.adventures.models import Adventure, Signup, SignupStatus
from app.modules.campaigns.models import Campaign, CampaignMember, Role
from app.modules.characters.models import Character
from app.modules.discord.models import DiscordOutbox
from app.modules.discord.outbox import cfg, enqueue
from app.modules.discord.roles import PENDING, campaign_for_guild, discord_role_change
from app.modules.discord.service import member_payload, payload, url
from app.modules.notifications.models import Notification
from app.modules.users.models import User

router = APIRouter(tags=["discord"])

Snowflake = Field(default="", pattern=r"^(\d{15,22})?$")

# View channels, send messages (+ in threads), embed links, read history, mention roles, manage roles,
# manage threads, create public threads, create and manage events.
BOT_PERMISSIONS = sum(1 << b for b in (10, 11, 38, 14, 16, 17, 28, 34, 35, 33, 44))


class RoleMap(BaseModel):
    player: str = Snowflake
    dm: str = Snowflake
    admin: str = Snowflake


class DiscordSettings(BaseModel):
    guild_id: str = Snowflake
    adventure_forum_id: str = Snowflake
    character_forum_id: str = Snowflake
    rewards_channel_id: str = Snowflake
    recap_channel_id: str = Snowflake
    market_channel_id: str = Snowflake
    proposals_channel_id: str = Snowflake
    rolls_channel_id: str = Snowflake
    ping_role_id: str = Snowflake
    events: bool = False
    role_map: RoleMap = Field(default_factory=RoleMap)


class DiscordSettingsOut(DiscordSettings):
    bot_enabled: bool
    invite_url: str | None


class MySettings(BaseModel):
    notify_new_adventures: bool
    discord_dms: bool
    has_discord: bool = False
    discord_enabled: bool = False  # Discord sign-in is configured, so the account can be linked


class MySettingsIn(BaseModel):
    notify_new_adventures: bool | None = None
    discord_dms: bool | None = None


def _settings_out(c: Campaign) -> DiscordSettingsOut:
    s = get_settings()
    invite = None
    if s.discord_client_id:
        invite = (f"https://discord.com/oauth2/authorize?client_id={s.discord_client_id}"
                  f"&scope=bot+applications.commands&permissions={BOT_PERMISSIONS}")
    data = DiscordSettings.model_validate(cfg(c)).model_dump()
    return DiscordSettingsOut(**data, bot_enabled=len(s.bot_api_token) >= 32, invite_url=invite)


@router.get("/campaigns/{campaign_id}/discord", response_model=DiscordSettingsOut)
def get_discord_settings(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> DiscordSettingsOut:
    m = get_membership(db, campaign_id, user)
    require(m, Role.admin)
    return _settings_out(m.campaign)


@router.put("/campaigns/{campaign_id}/discord", response_model=DiscordSettingsOut)
def put_discord_settings(campaign_id: uuid.UUID, body: DiscordSettings, user: CurrentUser, db: DB) -> DiscordSettingsOut:
    m = get_membership(db, campaign_id, user)
    require(m, Role.admin)
    if body.guild_id:
        for other in db.scalars(select(Campaign).where(Campaign.id != campaign_id)):
            if cfg(other).get("guild_id") == body.guild_id:
                raise HTTPException(409, f"That Discord server is already linked to “{other.name}”")
    # Keep DM roles given in Discord to people who haven't joined yet (see discord/roles.py).
    m.campaign.discord = {**body.model_dump(), PENDING: cfg(m.campaign).get(PENDING) or []}
    audit(db, "campaign.discord", actor_id=user.id, campaign_id=campaign_id, guild=body.guild_id)
    enqueue(db, campaign_id, "sync")
    db.commit()
    return _settings_out(m.campaign)


@router.get("/campaigns/{campaign_id}/my-settings", response_model=MySettings)
def my_settings(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> MySettings:
    get_membership(db, campaign_id, user)
    mem = db.scalar(select(CampaignMember).where(CampaignMember.campaign_id == campaign_id,
                                                  CampaignMember.user_id == user.id))
    return MySettings(notify_new_adventures=bool(mem and mem.notify_new_adventures), discord_dms=user.discord_dms,
                      has_discord=user.discord_id is not None,
                      discord_enabled=bool(get_settings().discord_client_id and get_settings().discord_client_secret))


@router.put("/campaigns/{campaign_id}/my-settings", response_model=MySettings)
def put_my_settings(campaign_id: uuid.UUID, body: MySettingsIn, user: CurrentUser, db: DB) -> MySettings:
    get_membership(db, campaign_id, user)
    mem = db.scalar(select(CampaignMember).where(CampaignMember.campaign_id == campaign_id,
                                                  CampaignMember.user_id == user.id))
    if body.notify_new_adventures is not None:
        if mem is None:
            raise HTTPException(409, "Join the campaign first")
        mem.notify_new_adventures = body.notify_new_adventures
    if body.discord_dms is not None:
        user.discord_dms = body.discord_dms
    db.commit()
    return my_settings(campaign_id, user, db)


# ---- the bot's API ----------------------------------------------------------


def require_bot(request: Request) -> None:
    if not bot_token_ok(request):
        raise HTTPException(404, "Not found")


bot = APIRouter(prefix="/bot", tags=["bot"], dependencies=[Depends(require_bot)])

RETRY_AFTER = timedelta(minutes=5)
MAX_ATTEMPTS = 5
DM_MAX_AGE = timedelta(days=1)


@bot.get("/config")
def bot_config(db: DB) -> dict:
    camps = [c for c in db.scalars(select(Campaign).where(Campaign.archived.is_(False))) if cfg(c).get("guild_id")]
    return {
        "public_url": get_settings().public_url,
        "campaigns": [{"id": str(c.id), "name": c.name, "guild_id": cfg(c)["guild_id"], "timezone": c.timezone}
                      for c in camps],
    }


def _buttons(db, n: Notification) -> list[dict]:
    d = n.data or {}
    if n.kind == "signup.pending" and d.get("signup_id"):
        sid = d["signup_id"]
        return [{"label": "Approve", "custom_id": f"m:decide:{sid}:approve", "style": "success"},
                {"label": "Reject", "custom_id": f"m:decide:{sid}:reject", "style": "danger"}]
    if n.kind == "adventure.new" and d.get("adventure_id"):
        return [{"label": "Sign up", "custom_id": f"m:signup:{d['adventure_id']}", "style": "primary"}]
    if n.kind == "adventure.reminder" and d.get("adventure_id"):
        adv = db.get(Adventure, uuid.UUID(d["adventure_id"]))
        if adv and adv.vtt_url.startswith("https://"):
            return [{"label": "Join the game table", "url": adv.vtt_url}]
    return []


@bot.get("/outbox")
def bot_outbox(db: DB, limit: int = 25) -> dict:
    now = utcnow()
    beat("discord_bot")
    limit = min(max(limit, 1), 100)
    # DMs are handed out once (marked sent as they leave): a lost acknowledgement or a second bot
    # must never send the same DM twice. A bot crash mid-batch can drop a DM, which is the lesser harm.
    notes = db.execute(
        select(Notification, User.discord_id).join(User, User.id == Notification.user_id)
        .where(Notification.discord_sent_at.is_(None), Notification.created_at > now - DM_MAX_AGE,
               User.discord_id.is_not(None), User.discord_dms.is_(True))
        .order_by(Notification.created_at).limit(limit)
        .with_for_update(of=Notification, skip_locked=True)
    ).all()
    for n, _ in notes:
        n.discord_sent_at = now
    items = list(db.scalars(
        select(DiscordOutbox).where(
            DiscordOutbox.done_at.is_(None), DiscordOutbox.attempts < MAX_ATTEMPTS,
            (DiscordOutbox.fetched_at.is_(None)) | (DiscordOutbox.fetched_at < now - RETRY_AFTER),
        ).order_by(DiscordOutbox.created_at).limit(limit).with_for_update(skip_locked=True)
    ))
    out_items = []
    for it in items:
        it.fetched_at = now
        out_items.append({"id": str(it.id), "kind": it.kind, "campaign_id": str(it.campaign_id), **payload(db, it)})
    db.commit()
    return {
        "notifications": [
            {"id": str(n.id), "discord_id": did, "kind": n.kind, "text": n.text,
             "url": url(n.link) if n.link else None, "buttons": _buttons(db, n)}
            for n, did in notes
        ],
        "items": out_items,
    }


class ItemAck(BaseModel):
    id: uuid.UUID
    ok: bool
    error: str = Field(default="", max_length=2000)
    thread_id: str | None = Field(default=None, pattern=r"^\d{15,22}$")
    # "" means the event was deleted
    event_id: str | None = Field(default=None, pattern=r"^(\d{15,22})?$")


class AckIn(BaseModel):
    notifications: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    items: list[ItemAck] = Field(default_factory=list, max_length=200)


@bot.post("/outbox/ack", status_code=204)
def bot_ack(body: AckIn, db: DB) -> None:
    now = utcnow()
    if body.notifications:
        for n in db.scalars(select(Notification).where(Notification.id.in_(body.notifications))):
            n.discord_sent_at = now
    for a in body.items:
        it = db.get(DiscordOutbox, a.id)
        if it is None or it.done_at:
            continue
        # Keep what the bot did create even when a later step failed, so a retry edits that forum
        # post instead of making a second one.
        _remember_ids(db, it, a)
        if not a.ok:
            it.attempts += 1
            it.last_error = a.error
            it.fetched_at = None
            if it.attempts >= MAX_ATTEMPTS:
                it.done_at = now  # give up; last_error says why
            continue
        it.done_at = now
    db.commit()


def _remember_ids(db, it: DiscordOutbox, a: "ItemAck") -> None:
    if it.kind == "adventure" and (adv := db.get(Adventure, it.ref_id)):
        if a.thread_id:
            adv.discord_message_id = a.thread_id
        if a.event_id is not None:
            adv.discord_event_id = a.event_id or None
    elif it.kind == "character" and a.thread_id and (ch := db.get(Character, it.ref_id)):
        ch.discord_thread_id = a.thread_id


@bot.get("/campaigns/{campaign_id}/members")
def bot_members(campaign_id: uuid.UUID, db: DB) -> list[dict]:
    """Desired Discord roles for every member with a Discord account (full reconcile)."""
    camp = db.get(Campaign, campaign_id)
    if camp is None:
        raise HTTPException(404, "Campaign not found")
    users = db.scalars(select(User).join(CampaignMember, CampaignMember.user_id == User.id).where(
        CampaignMember.campaign_id == campaign_id, User.discord_id.is_not(None)))
    return [p for u in users if (p := member_payload(db, camp, u)).get("action") == "roles"]


class RoleChangeIn(BaseModel):
    discord_id: str = Field(pattern=r"^\d{15,22}$")
    added: list[str] = Field(default_factory=list, max_length=250)
    removed: list[str] = Field(default_factory=list, max_length=250)


@bot.post("/guilds/{guild_id}/role-change")
def bot_role_change(guild_id: str, body: RoleChangeIn, db: DB) -> dict:
    """Someone's roles changed in Discord: the DM role given or taken by hand updates Marches."""
    camp = campaign_for_guild(db, guild_id)
    if camp is None:
        return {"result": "ignored"}
    result = discord_role_change(db, camp, body.discord_id, body.added, body.removed)
    db.commit()
    if result == "changed":
        user = db.scalar(select(User).where(User.discord_id == body.discord_id))
        publish_user(user.id, "membership.changed", campaign_id=camp.id)
    return {"result": result}


@bot.get("/campaigns/{campaign_id}/signups")
def bot_my_signups(campaign_id: uuid.UUID, discord_id: str, db: DB) -> list[dict]:
    """A Discord user's live signups, for /withdraw autocomplete."""
    user = db.scalar(select(User).where(User.discord_id == discord_id))
    if user is None:
        return []
    rows = db.execute(
        select(Signup, Adventure).join(Adventure, Adventure.id == Signup.adventure_id)
        .where(Adventure.campaign_id == campaign_id, Signup.user_id == user.id,
               Signup.status.in_((SignupStatus.pending.value, SignupStatus.confirmed.value,
                                  SignupStatus.waitlisted.value)))
        .order_by(Adventure.starts_at)
    ).all()
    return [{"signup_id": str(s.id), "adventure_id": str(a.id), "title": a.title, "status": s.status} for s, a in rows]

