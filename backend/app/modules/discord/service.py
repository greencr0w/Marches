"""What Marches asks the Discord bot to do, and how it should look.

The bot never touches the database. Marches writes DiscordOutbox rows in the same transaction as
the change, and the bot fetches them with their content already rendered (see payload()).
"""

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import utcnow
from app.modules.adventures.models import Adventure, AdventureStatus, Signup, SignupStatus
from app.modules.adventures.service import adventure_link, confirmed_count, state, waitlist
from app.modules.campaigns.models import Campaign, CampaignMember, Role
from app.modules.characters.models import Character, CharacterStatus
from app.modules.discord.models import DiscordOutbox
from app.modules.discord.outbox import cfg
from app.modules.users.models import User

SKIP: dict[str, Any] = {"action": "skip"}
ROLE_KEYS = ("player", "dm", "admin")


def url(path: str) -> str:
    return get_settings().public_url.rstrip("/") + path


def mention(u: User | None) -> str:
    if u is None:
        return "nobody yet"
    return f"<@{u.discord_id}>" if u.discord_id else u.display_name


def _clip(text: str, n: int) -> str:
    text = text.strip()
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


# ---- adventures -------------------------------------------------------------

STATE_PREFIX = {"full": "[Full] ", "completed": "[Done] ", "cancelled": "[Cancelled] "}


def adventure_payload(db: Session, adv: Adventure, camp: Campaign) -> dict:
    c = cfg(camp)
    forum = c.get("adventure_forum_id")
    if not forum or (adv.status == AdventureStatus.draft.value and not adv.discord_message_id):
        return SKIP
    if not adv.discord_message_id:
        # Never post a hub-gated adventure the players haven't unlocked yet: the forum is public.
        from app.modules.hubs.gating import evaluate, players_can_see

        if not players_can_see(adv, evaluate(db, [adv])[adv.id]):
            return SKIP
    n_conf = confirmed_count(db, adv)
    n_wait = len(waitlist(db, adv))
    st = state(adv, n_conf)
    dm = db.get(User, adv.dm_id) if adv.dm_id else None
    link = url(adventure_link(adv))

    party = db.execute(
        select(Character.name, User).join(Signup, Signup.character_id == Character.id)
        .join(User, User.id == Signup.user_id)
        .where(Signup.adventure_id == adv.id,
               Signup.status.in_((SignupStatus.confirmed.value, SignupStatus.attended.value)))
        .order_by(Signup.queued_at)
    ).all()

    lines = []
    if adv.starts_at:
        ts = int(adv.starts_at.timestamp())
        hours = round(adv.duration_minutes / 60, 1)
        lines.append(f"🗓️ <t:{ts}:F> (<t:{ts}:R>) · {hours:g} h")
    else:
        lines.append("🗓️ Time to be decided")
    seats = f"{n_conf}/{adv.max_players} seats" + (f" · {n_wait} on the waitlist" if n_wait else "")
    lines.append(f"DM {mention(dm)} · Levels {adv.level_min}–{adv.level_max} · {seats}")
    if adv.destination:
        lines.append(f"Heading for {adv.destination}")
    if adv.tags:
        lines.append(" ".join(f"`{t}`" for t in adv.tags))
    if adv.signup_mode == "approval":
        lines.append("The DM approves signups.")
    if adv.summary:
        lines += ["", _clip(adv.summary, 1200)]
    if party:
        lines += ["", "**Party:** " + ", ".join(f"{name} ({mention(u)})" for name, u in party)]
    if adv.status == AdventureStatus.cancelled.value:
        lines += ["", f"**Cancelled.** {adv.cancelled_reason}".strip()]
    lines += ["", f"[Open in Marches]({link})"]

    open_ = adv.status == AdventureStatus.open.value
    buttons = []
    if open_:
        buttons = [
            {"label": "Join waitlist" if st == "full" else "Sign up", "custom_id": f"m:signup:{adv.id}", "style": "primary"},
            {"label": "Withdraw", "custom_id": f"m:withdraw:{adv.id}", "style": "secondary"},
        ]

    event: dict | None = None
    if c.get("events") and adv.starts_at:
        if open_ and adv.starts_at > utcnow():
            event = {
                "name": _clip(adv.title, 100),
                "description": _clip(f"{adv.summary}\n\n{link}", 1000),
                "start": adv.starts_at.isoformat(),
                "end": (adv.starts_at + timedelta(minutes=adv.duration_minutes)).isoformat(),
                "location": _clip(link, 100),
            }
        elif adv.discord_event_id and adv.status == AdventureStatus.cancelled.value:
            event = {"delete": True}
    date = adv.starts_at.strftime("%d %b") + " · " if adv.starts_at else ""
    return {
        "action": "upsert",
        "forum_id": forum,
        "thread_id": adv.discord_message_id,
        "event_id": adv.discord_event_id,
        "thread_name": _clip(STATE_PREFIX.get(st, "") + date + adv.title, 100),
        "content": "\n".join(lines)[:1900],
        "ping_role_id": c.get("ping_role_id") if not adv.discord_message_id else None,
        "buttons": buttons,
        "link": link,
        "event": event,
        "archive": adv.status in (AdventureStatus.completed.value, AdventureStatus.cancelled.value),
    }


# ---- characters -------------------------------------------------------------

CHAR_LABEL = {
    "pending": "Waiting for approval",
    "rejected": "Returned for changes",
    "active": "Approved",
    "retired": "Retired",
    "deceased": "Deceased",
    "missing": "Missing",
}


def character_payload(db: Session, ch: Character, camp: Campaign) -> dict:
    forum = cfg(camp).get("character_forum_id")
    if not forum or (not ch.discord_thread_id and ch.status != CharacterStatus.pending.value):
        return SKIP
    owner = db.get(User, ch.owner_id) if ch.owner_id else None
    link = url(f"/c/{camp.id}/characters/{ch.id}")
    who = " · ".join(x for x in (ch.ancestry, ch.char_class, ch.background) if x)
    lines = [f"**{ch.name}**" + (f" — {who}" if who else ""), f"Player: {mention(owner)}"]
    if ch.sheet_url:
        lines.append(f"Sheet: {ch.sheet_url}")
    if ch.biography and "biography" not in (ch.hidden_sections or []):
        lines += ["", _clip(ch.biography, 1000)]
    if (ch.system_data or {}).get("sheet_review"):
        lines += ["", "**Sheet changes are waiting for a DM** (level, class or new magic items)."]
    if ch.review_note and ch.status == CharacterStatus.rejected.value:
        lines += ["", f"**DM note:** {_clip(ch.review_note, 400)}"]
    lines += ["", f"Status: **{CHAR_LABEL.get(ch.status, ch.status)}** · [Open in Marches]({link})"]
    return {
        "action": "upsert",
        "forum_id": forum,
        "thread_id": ch.discord_thread_id,
        "thread_name": _clip(f"{ch.name} · {CHAR_LABEL.get(ch.status, ch.status)}", 100),
        "content": "\n".join(lines)[:1900],
        "buttons": [],
        "link": link,
        "archive": ch.status not in (CharacterStatus.pending.value, CharacterStatus.rejected.value),
    }


# ---- roles ------------------------------------------------------------------


def member_payload(db: Session, camp: Campaign, user: User) -> dict:
    c = cfg(camp)
    role_map = {k: v for k, v in (c.get("role_map") or {}).items() if k in ROLE_KEYS and v}
    if not user.discord_id or not role_map:
        return SKIP
    m = db.scalar(select(CampaignMember).where(CampaignMember.campaign_id == camp.id,
                                                CampaignMember.user_id == user.id))
    # Roles stack: a DM also gets the player role, an admin all three, so channel permissions
    # written for players still apply to them.
    rank = Role(m.role).rank if m else 0
    want = {rid for key, rid in role_map.items() if Role(key).rank <= rank}
    return {
        "action": "roles",
        "guild_id": c["guild_id"],
        "discord_id": user.discord_id,
        "add": sorted(want),
        "remove": sorted(set(role_map.values()) - want),
    }


def payload(db: Session, item: DiscordOutbox) -> dict:
    camp = db.get(Campaign, item.campaign_id)
    if camp is None:
        return SKIP
    if item.kind == "adventure":
        adv = db.get(Adventure, item.ref_id)
        return adventure_payload(db, adv, camp) if adv else SKIP
    if item.kind == "character":
        ch = db.get(Character, item.ref_id)
        return character_payload(db, ch, camp) if ch else SKIP
    if item.kind == "member":
        user = db.get(User, item.ref_id)
        return member_payload(db, camp, user) if user else SKIP
    if item.kind == "sync":
        return {"action": "sync", "campaign_id": str(camp.id)}
    if item.kind == "post":
        return {"action": "post", **item.payload}
    if item.kind == "archive":
        return {"action": "archive", **item.payload}
    return SKIP
