"""Seat, waitlist and fairness rules for adventures."""

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.modules.adventures.models import ACTIVE_SIGNUP, Adventure, AdventureStatus, Signup, SignupStatus
from app.modules.campaigns.models import Campaign, CampaignMember
from app.modules.discord.outbox import enqueue
from app.modules.notifications.service import flush_events, notify

FAIRNESS_WINDOW = timedelta(days=30)


def copy_of(src: Adventure, **overrides) -> Adventure:
    """A new adventure with the same details as src (no time, signups or Discord posts)."""
    fields = {
        "campaign_id": src.campaign_id, "dm_id": src.dm_id, "title": src.title, "summary": src.summary,
        "duration_minutes": src.duration_minutes, "min_players": src.min_players, "max_players": src.max_players,
        "level_min": src.level_min, "level_max": src.level_max, "start_hex_id": src.start_hex_id,
        "destination": src.destination, "vtt_url": src.vtt_url, "tags": list(src.tags or []),
        "content_notes": list(src.content_notes or []),
        "rep_requirements": list(src.rep_requirements or []),
        "attributes": dict(src.attributes or {}), "signup_mode": src.signup_mode,
        "status": AdventureStatus.draft.value, "cloned_from_id": src.id, "hub_id": src.hub_id,
        "prerequisites": list(src.prerequisites or []), "gate_override": src.gate_override,
    }
    fields.update(overrides)
    return Adventure(**fields)


def parse_local(value: str, tz: str) -> datetime:
    try:
        naive = datetime.fromisoformat(value)
    except ValueError:
        raise HTTPException(422, "Times look like 2026-12-20T19:30") from None
    if naive.tzinfo is None:
        naive = naive.replace(tzinfo=ZoneInfo(tz))
    return naive.astimezone(UTC)


def to_local(dt: datetime | None, tz: str) -> str | None:
    return dt.astimezone(ZoneInfo(tz)).strftime("%Y-%m-%dT%H:%M") if dt else None


def adventure_link(adv: Adventure) -> str:
    return f"/c/{adv.campaign_id}/adventures/{adv.id}"


def counts(db: Session, adventure_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, int]]:
    out: dict[uuid.UUID, dict[str, int]] = {a: {} for a in adventure_ids}
    if not adventure_ids:
        return out
    rows = db.execute(
        select(Signup.adventure_id, Signup.status, func.count())
        .where(Signup.adventure_id.in_(adventure_ids))
        .group_by(Signup.adventure_id, Signup.status)
    )
    for aid, status, n in rows:
        out[aid][status] = n
    return out


def state(adv: Adventure, confirmed: int, now: datetime | None = None) -> str:
    now = now or utcnow()
    if adv.status == AdventureStatus.draft.value:
        return "scheduled" if adv.publish_at and adv.publish_at > now else "draft"
    if adv.status == AdventureStatus.open.value:
        return "full" if confirmed >= adv.max_players else "open"
    return adv.status


def publish_due(db: Session, campaign_id: uuid.UUID | None = None) -> list[Adventure]:
    """Open scheduled adventures whose publish time has passed. Run by Celery beat and lazily on reads."""
    now = utcnow()
    stmt = select(Adventure).where(
        Adventure.status == AdventureStatus.draft.value, Adventure.publish_at.is_not(None),
        Adventure.publish_at <= now,
    )
    if campaign_id:
        stmt = stmt.where(Adventure.campaign_id == campaign_id)
    due = list(db.scalars(stmt.with_for_update(skip_locked=True)))
    for adv in due:
        adv.status = AdventureStatus.open.value
        adv.published_at = now
        announce_open(db, adv)
    # Gated adventures are announced when players can first see them (hub found, rumour heard...).
    from app.modules.hubs.gating import announce_unlocked

    unlocked = announce_unlocked(db, campaign_id)
    from app.modules.scheduling.service import run_series

    made = run_series(db, campaign_id)
    due = due + made
    if due or unlocked or db.dirty or db.new:
        db.commit()
        flush_events(db)
    return due


def announce_open(db: Session, adv: Adventure) -> None:
    """An adventure just opened: tell members who opted in and have a character who qualifies.

    Does nothing while the adventure is still gated (hub undiscovered, prerequisites unmet):
    hubs.gating.announce_unlocked calls this again once players can see it.
    """
    from app.modules.characters.models import Character, CharacterStatus
    from app.modules.characters.progress import levels
    from app.modules.hubs.gating import evaluate, players_can_see

    if adv.announced_at is not None or not players_can_see(adv, evaluate(db, [adv])[adv.id]):
        return
    adv.announced_at = utcnow()
    enqueue(db, adv.campaign_id, "adventure", adv.id)
    from app.modules.proposals.router import announce_claimed_open

    told = announce_claimed_open(db, adv)  # from a player's proposal: its party hears first
    opted = set(db.scalars(select(CampaignMember.user_id).where(
        CampaignMember.campaign_id == adv.campaign_id, CampaignMember.notify_new_adventures.is_(True),
    ))) - {adv.dm_id} - told
    if not opted:
        return
    chars = list(db.scalars(select(Character).where(
        Character.campaign_id == adv.campaign_id, Character.status == CharacterStatus.active.value,
        Character.owner_id.in_(opted),
    )))
    campaign = db.get(Campaign, adv.campaign_id)
    lv = levels(db, campaign, chars)
    eligible: dict[uuid.UUID, str] = {}
    for c in chars:
        if adv.level_min <= lv[c.id] <= adv.level_max and c.owner_id:
            eligible.setdefault(c.owner_id, c.name)
    for user_id, name in eligible.items():
        notify(db, user_id, adv.campaign_id, "adventure.new",
               f"New adventure “{adv.title}” (levels {adv.level_min}–{adv.level_max}) is open, and {name} can go.",
               adventure_link(adv), adventure_id=adv.id)


REMINDER_LEAD = timedelta(minutes=30)


def send_reminders(db: Session, now: datetime | None = None) -> int:
    """Remind the party and the DM 30 minutes before an adventure starts. Run by Celery beat."""
    now = now or utcnow()
    due = list(db.scalars(select(Adventure).where(
        Adventure.status == AdventureStatus.open.value, Adventure.reminded_at.is_(None),
        Adventure.starts_at.is_not(None), Adventure.starts_at > now, Adventure.starts_at <= now + REMINDER_LEAD,
    ).with_for_update(skip_locked=True)))
    for adv in due:
        mins = max(1, round((adv.starts_at - now).total_seconds() / 60))
        users = set(db.scalars(select(Signup.user_id).where(
            Signup.adventure_id == adv.id, Signup.status == SignupStatus.confirmed.value)))
        if adv.dm_id:
            users.add(adv.dm_id)
        for uid in users:
            notify(db, uid, adv.campaign_id, "adventure.reminder", f"“{adv.title}” starts in {mins} minutes.",
                   adventure_link(adv), adventure_id=adv.id)
        adv.reminded_at = now
    if due:
        db.commit()
        flush_events(db)
    return len(due)


def fairness(db: Session, campaign_id: uuid.UUID, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, dict]:
    """Per player: ever played here, last session date, sessions in the last 30 days."""
    if not user_ids:
        return {}
    since = utcnow() - FAIRNESS_WINDOW
    played_at = func.coalesce(Adventure.starts_at, Adventure.completed_at)
    rows = db.execute(
        select(
            Signup.user_id,
            func.count(),
            func.max(played_at),
            func.count().filter(played_at >= since),
        )
        .join(Adventure, Adventure.id == Signup.adventure_id)
        .where(
            Adventure.campaign_id == campaign_id, Signup.user_id.in_(user_ids),
            Signup.status == SignupStatus.attended.value,
        )
        .group_by(Signup.user_id)
    )
    out = {u: {"new_player": True, "last_played": None, "sessions_30d": 0} for u in user_ids}
    for uid, total, last, recent in rows:
        out[uid] = {"new_player": total == 0, "last_played": last, "sessions_30d": recent}
    return out


def waitlist(db: Session, adv: Adventure) -> list[Signup]:
    """Waitlisted signups in promotion order, by the campaign's policy."""
    rows = list(db.scalars(
        select(Signup).where(Signup.adventure_id == adv.id, Signup.status == SignupStatus.waitlisted.value)
        .order_by(Signup.queued_at)
    ))
    campaign = db.get(Campaign, adv.campaign_id)
    if campaign and campaign.waitlist_policy == "fewest_recent" and rows:
        f = fairness(db, adv.campaign_id, {s.user_id for s in rows})
        rows.sort(key=lambda s: (f[s.user_id]["sessions_30d"], s.queued_at))
    return rows


def confirmed_count(db: Session, adv: Adventure) -> int:
    return db.scalar(
        select(func.count()).select_from(Signup)
        .where(Signup.adventure_id == adv.id, Signup.status == SignupStatus.confirmed.value)
    ) or 0


def _still_eligible(db: Session, adv: Adventure, s: Signup) -> str | None:
    """Why a waitlisted signup can no longer take a seat, or None if it still can."""
    from app.modules.characters.models import Character, CharacterStatus
    from app.modules.characters.progress import levels

    if db.scalar(select(CampaignMember.id).where(
        CampaignMember.campaign_id == adv.campaign_id, CampaignMember.user_id == s.user_id,
    )) is None:
        return "left the campaign"
    ch = db.get(Character, s.character_id)
    if ch is None or ch.status != CharacterStatus.active.value or ch.owner_id != s.user_id:
        return "character is no longer active"
    campaign = db.get(Campaign, adv.campaign_id)
    level = levels(db, campaign, [ch])[ch.id]
    if not adv.level_min <= level <= adv.level_max:
        return f"character is no longer level {adv.level_min}-{adv.level_max}"
    try:
        check_conflict(db, adv, ch.id)
    except HTTPException:
        return "character is booked elsewhere at that time"
    from app.modules.factions.service import unmet_requirements

    if unmet := unmet_requirements(db, adv.rep_requirements, ch.id):
        return "character no longer has " + " and ".join(unmet)
    return None


def fill_seats(db: Session, adv: Adventure) -> list[Signup]:
    """Promote from the waitlist into any free seats, notifying each promoted player.
    Signups that can no longer go (character retired, out of level range, player left) are dropped."""
    if adv.status != AdventureStatus.open.value:
        return []
    free = adv.max_players - confirmed_count(db, adv)
    promoted: list[Signup] = []
    for s in waitlist(db, adv):
        if free <= 0:
            break
        why = _still_eligible(db, adv, s)
        if why:
            s.status, s.decided_at = SignupStatus.withdrawn.value, utcnow()
            notify(db, s.user_id, adv.campaign_id, "signup.removed",
                   f"You were taken off the waitlist for “{adv.title}”: {why}.", adventure_link(adv),
                   adventure_id=adv.id)
            continue
        s.status = SignupStatus.confirmed.value
        s.decided_at = utcnow()
        promoted.append(s)
        free -= 1
        notify(db, s.user_id, adv.campaign_id, "signup.promoted",
               f"A seat opened up: you're now in “{adv.title}”.", adventure_link(adv), adventure_id=adv.id)
    return promoted


def withdraw_member(db: Session, campaign_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """A player left or was removed: drop their live signups and refill the seats they held."""
    rows = list(db.execute(
        select(Signup, Adventure).join(Adventure, Adventure.id == Signup.adventure_id)
        .where(Adventure.campaign_id == campaign_id, Signup.user_id == user_id, Signup.status.in_(ACTIVE_SIGNUP))
    ))
    for s, adv in rows:
        db.refresh(adv, with_for_update=True)
        was = s.status
        s.status, s.decided_at = SignupStatus.withdrawn.value, utcnow()
        db.flush()
        if was == SignupStatus.confirmed.value:
            fill_seats(db, adv)
        enqueue(db, adv.campaign_id, "adventure", adv.id)


def seat_or_waitlist(db: Session, adv: Adventure, s: Signup) -> None:
    db.flush()
    if confirmed_count(db, adv) < adv.max_players:
        s.status = SignupStatus.confirmed.value
        notify(db, s.user_id, adv.campaign_id, "signup.confirmed",
               f"You're confirmed for “{adv.title}”.", adventure_link(adv), adventure_id=adv.id)
    else:
        s.status = SignupStatus.waitlisted.value
        notify(db, s.user_id, adv.campaign_id, "signup.waitlisted",
               f"“{adv.title}” is full, so you're on the waitlist. You'll move up automatically if a seat opens.",
               adventure_link(adv), adventure_id=adv.id)
    s.decided_at = utcnow()


def check_conflict(db: Session, adv: Adventure, character_id: uuid.UUID) -> None:
    """A character can't be booked into two adventures that overlap in time."""
    if adv.starts_at is None:
        return
    end = adv.starts_at + timedelta(minutes=adv.duration_minutes)
    other_end = Adventure.starts_at + func.make_interval(0, 0, 0, 0, 0, Adventure.duration_minutes)
    clash = db.scalar(
        select(Adventure.title)
        .join(Signup, Signup.adventure_id == Adventure.id)
        .where(
            Signup.character_id == character_id, Signup.status.in_(ACTIVE_SIGNUP), Adventure.id != adv.id,
            Adventure.status == AdventureStatus.open.value, Adventure.starts_at.is_not(None),
            and_(Adventure.starts_at < end, other_end > adv.starts_at),
        )
        .limit(1)
    )
    if clash:
        raise HTTPException(409, f"That character is already booked for “{clash}” at the same time")
