"""Seat, waitlist and fairness rules for adventures."""

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.modules.adventures.models import ACTIVE_SIGNUP, Adventure, AdventureStatus, Signup, SignupStatus
from app.modules.campaigns.models import Campaign
from app.modules.notifications.service import notify

FAIRNESS_WINDOW = timedelta(days=30)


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
    if due:
        db.commit()
    return due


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


def fill_seats(db: Session, adv: Adventure) -> list[Signup]:
    """Promote from the waitlist into any free seats, notifying each promoted player."""
    if adv.status != AdventureStatus.open.value:
        return []
    free = adv.max_players - confirmed_count(db, adv)
    promoted = []
    for s in waitlist(db, adv)[: max(free, 0)]:
        s.status = SignupStatus.confirmed.value
        s.decided_at = utcnow()
        promoted.append(s)
        notify(db, s.user_id, adv.campaign_id, "signup.promoted",
               f"A seat opened up: you're now in “{adv.title}”.", adventure_link(adv), adventure_id=adv.id)
    return promoted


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
