import secrets
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, Membership, get_membership, require
from app.core.events import publish
from app.modules.adventures.models import (
    ACTIVE_SIGNUP,
    Adventure,
    AdventureStatus,
    Availability,
    Signup,
    SignupStatus,
)
from app.modules.adventures.service import adventure_link, announce_open, parse_local, publish_due, to_local
from app.modules.campaigns.models import Campaign, CampaignMember, Role
from app.modules.discord.outbox import enqueue
from app.modules.hubs.gating import visible_ids
from app.modules.notifications.service import flush_events, notify
from app.modules.scheduling.models import AdventureSeries, CalendarFeed, TimePoll, TimePollVote
from app.modules.scheduling.service import (
    adventure_event,
    ics,
    latest_in,
    occurrence_local,
    run_series,
    upcoming,
)
from app.modules.users.models import User

router = APIRouter(tags=["scheduling"])

# ---- calendar feeds -----------------------------------------------------------------------------


class CalendarOut(BaseModel):
    url: str
    campaign_urls: dict[str, str]


def _feed(db: Session, user: User, reset: bool = False) -> CalendarFeed:
    feed = db.scalar(select(CalendarFeed).where(CalendarFeed.user_id == user.id))
    if feed is None:
        feed = CalendarFeed(user_id=user.id, token=secrets.token_urlsafe(32))
        db.add(feed)
    elif reset:
        feed.token = secrets.token_urlsafe(32)
    db.commit()
    return feed


def _calendar_out(db: Session, user: User, feed: CalendarFeed) -> CalendarOut:
    base = get_settings().public_url.rstrip("/") + f"/api/calendar/{feed.token}"
    cids = db.scalars(select(CampaignMember.campaign_id).where(CampaignMember.user_id == user.id))
    return CalendarOut(url=base + ".ics", campaign_urls={str(c): f"{base}/campaigns/{c}.ics" for c in cids})


@router.get("/me/calendar", response_model=CalendarOut)
def my_calendar(user: CurrentUser, db: DB) -> CalendarOut:
    """Private calendar addresses for this member. Anyone with one can read it, so it can be reset."""
    return _calendar_out(db, user, _feed(db, user))


@router.post("/me/calendar/reset", response_model=CalendarOut)
def reset_calendar(user: CurrentUser, db: DB) -> CalendarOut:
    return _calendar_out(db, user, _feed(db, user, reset=True))


def _feed_user(db: Session, token: str) -> User:
    feed = db.scalar(select(CalendarFeed).where(CalendarFeed.token == token))
    user = db.get(User, feed.user_id) if feed else None
    if feed is None or user is None:
        raise HTTPException(404, "Unknown calendar address. Copy a new one from Marches.")
    if feed.last_read_at is None or utcnow() - feed.last_read_at > timedelta(minutes=10):
        feed.last_read_at = utcnow()
        db.commit()
    return user


def _ics_response(body: str) -> Response:
    return Response(body, media_type="text/calendar; charset=utf-8",
                    headers={"Cache-Control": "private, max-age=600", "Content-Disposition": 'inline; filename="marches.ics"'})


def _window():
    now = utcnow()
    return now - timedelta(days=60), now + timedelta(days=400)


def _dm_names(db: Session, advs: list[Adventure]) -> dict:
    ids = {a.dm_id for a in advs if a.dm_id}
    return {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


@router.get("/calendar/{token}.ics", include_in_schema=False)
def personal_feed(token: str, db: DB) -> Response:
    """Adventures this member is signed up for or running, in every campaign they belong to."""
    user = _feed_user(db, token)
    start, end = _window()
    member_of = select(CampaignMember.campaign_id).where(CampaignMember.user_id == user.id)
    mine = select(Signup.adventure_id).where(
        Signup.user_id == user.id, Signup.status.in_((*ACTIVE_SIGNUP, SignupStatus.attended.value)))
    advs = list(db.scalars(select(Adventure).where(
        Adventure.campaign_id.in_(member_of), Adventure.starts_at.is_not(None),
        Adventure.starts_at.between(start, end), Adventure.status != AdventureStatus.draft.value,
        or_(Adventure.dm_id == user.id, Adventure.id.in_(mine)),
    ).order_by(Adventure.starts_at)))
    status = {s.adventure_id: s.status for s in db.scalars(select(Signup).where(
        Signup.user_id == user.id, Signup.adventure_id.in_([a.id for a in advs]),
        Signup.status.in_((*ACTIVE_SIGNUP, SignupStatus.attended.value))))}
    camps = {c.id: c for c in db.scalars(select(Campaign).where(Campaign.id.in_({a.campaign_id for a in advs})))}
    dms = _dm_names(db, advs)
    notes = {"waitlisted": "You're on the waitlist.", "pending": "Waiting for the DM to approve your signup."}
    events = [adventure_event(a, camps[a.campaign_id], dms.get(a.dm_id),
                              "You're running this." if a.dm_id == user.id else notes.get(status.get(a.id), ""))
              for a in advs]
    return _ics_response(ics("Marches: my adventures", events))


@router.get("/calendar/{token}/campaigns/{campaign_id}.ics", include_in_schema=False)
def campaign_feed(token: str, campaign_id: uuid.UUID, db: DB) -> Response:
    """Every adventure this member can see in one campaign: open ones to sign up for, and their own."""
    user = _feed_user(db, token)
    m = get_membership(db, campaign_id, user)
    publish_due(db, campaign_id)
    start, end = _window()
    rows = list(db.scalars(select(Adventure).where(
        Adventure.campaign_id == campaign_id, Adventure.starts_at.is_not(None),
        Adventure.starts_at.between(start, end), Adventure.status != AdventureStatus.draft.value,
    ).order_by(Adventure.starts_at)))
    seen = visible_ids(db, rows, user.id, m.is_dm)
    advs = [a for a in rows if a.id in seen]
    dms = _dm_names(db, advs)
    events = [adventure_event(a, m.campaign, dms.get(a.dm_id)) for a in advs]
    return _ics_response(ics(f"Marches: {m.campaign.name}", events))


# ---- repeating adventures -----------------------------------------------------------------------


class SeriesIn(BaseModel):
    every_weeks: int = Field(1, ge=1, le=8)
    post_days_before: int = Field(7, ge=0, le=60)
    until: date | None = None
    max_occurrences: int | None = Field(None, ge=2, le=520)


class SeriesPatch(BaseModel):
    every_weeks: int | None = Field(None, ge=1, le=8)
    post_days_before: int | None = Field(None, ge=0, le=60)
    until: date | None = None
    max_occurrences: int | None = Field(None, ge=2, le=520)
    paused: bool | None = None
    skip_dates: list[str] | None = Field(None, max_length=100)

    @field_validator("skip_dates")
    @classmethod
    def _dates(cls, v):
        if v is None:
            return v
        try:
            return sorted({date.fromisoformat(d).isoformat() for d in v})
        except ValueError:
            raise ValueError("Dates look like 2026-12-31") from None


class SeriesOut(BaseModel):
    id: uuid.UUID
    campaign_id: uuid.UUID
    dm_id: uuid.UUID | None
    title: str
    latest_adventure_id: uuid.UUID | None
    every_weeks: int
    weekday: int  # 0 = Monday
    time_local: str
    timezone: str
    post_days_before: int
    until: date | None
    max_occurrences: int | None
    created_count: int
    skip_dates: list[str]
    paused: bool
    ended: bool
    next_local: list[str]
    can_manage: bool


def _series_out(db: Session, s: AdventureSeries, m: Membership) -> SeriesOut:
    latest = latest_in(db, s)
    anchor = datetime.fromisoformat(s.anchor_local)
    return SeriesOut(
        id=s.id, campaign_id=s.campaign_id, dm_id=s.dm_id, title=latest.title if latest else "(no adventures left)",
        latest_adventure_id=latest.id if latest else None, every_weeks=s.every_weeks, weekday=anchor.weekday(),
        time_local=anchor.strftime("%H:%M"), timezone=m.campaign.timezone, post_days_before=s.post_days_before,
        until=s.until, max_occurrences=s.max_occurrences, created_count=s.created_count,
        skip_dates=list(s.skip_dates or []), paused=s.paused, ended=s.ended_at is not None,
        next_local=[] if s.ended_at else [d.strftime("%Y-%m-%dT%H:%M") for d in upcoming(s, 6)],
        can_manage=m.is_admin or (m.is_dm and s.dm_id == m.user.id),
    )


def _done(db: Session, campaign_id: uuid.UUID) -> None:
    db.commit()
    flush_events(db)
    publish(campaign_id, "adventures.updated")


@router.post("/adventures/{adv_id}/series", response_model=SeriesOut, status_code=201)
def start_series(adv_id: uuid.UUID, body: SeriesIn, user: CurrentUser, db: DB) -> SeriesOut:
    """Repeat this adventure every N weeks at the same local time. Each copy opens for signups
    `post_days_before` days ahead; the latest copy is the template for the next."""
    adv = db.get(Adventure, adv_id)
    if adv is None:
        raise HTTPException(404, "Adventure not found")
    m = get_membership(db, adv.campaign_id, user)
    if not (m.is_admin or (m.is_dm and adv.dm_id == user.id)):
        raise HTTPException(403, "Only this adventure's DM or a campaign admin can do that")
    if adv.series_id is not None:
        raise HTTPException(409, "This adventure already repeats")
    if adv.starts_at is None:
        raise HTTPException(422, "Give the adventure a time first; the series repeats it")
    if adv.status in (AdventureStatus.cancelled.value, AdventureStatus.completed.value):
        raise HTTPException(409, "Start a series from an upcoming adventure")
    if body.until and body.until < adv.starts_at.date():
        raise HTTPException(422, "The end date is before the first adventure")
    s = AdventureSeries(campaign_id=adv.campaign_id, dm_id=adv.dm_id, anchor_local=to_local(adv.starts_at, m.campaign.timezone),
                        every_weeks=body.every_weeks, post_days_before=body.post_days_before, until=body.until,
                        max_occurrences=body.max_occurrences, next_index=1, created_count=1, skip_dates=[])
    db.add(s)
    db.flush()
    adv.series_id = s.id
    audit(db, "series.create", actor_id=user.id, campaign_id=adv.campaign_id, target_type="adventure_series",
          target_id=s.id, adventure=adv.id, every_weeks=s.every_weeks)
    run_series(db, adv.campaign_id)
    _done(db, adv.campaign_id)
    return _series_out(db, s, m)


@router.get("/campaigns/{campaign_id}/series", response_model=list[SeriesOut])
def list_series(campaign_id: uuid.UUID, user: CurrentUser, db: DB, include_ended: bool = False) -> list[SeriesOut]:
    m = get_membership(db, campaign_id, user)
    require(m, Role.dm)
    stmt = select(AdventureSeries).where(AdventureSeries.campaign_id == campaign_id)
    if not include_ended:
        stmt = stmt.where(AdventureSeries.ended_at.is_(None))
    return [_series_out(db, s, m) for s in db.scalars(stmt.order_by(AdventureSeries.created_at))]


def _manage_series(db: Session, series_id: uuid.UUID, user: User) -> tuple[AdventureSeries, Membership]:
    s = db.get(AdventureSeries, series_id)
    if s is None:
        raise HTTPException(404, "Series not found")
    m = get_membership(db, s.campaign_id, user)
    if not (m.is_admin or (m.is_dm and s.dm_id == user.id)):
        raise HTTPException(403 if m.is_dm else 404, "Only the series' DM or a campaign admin can do that")
    db.refresh(s, with_for_update=True)
    return s, m


@router.patch("/series/{series_id}", response_model=SeriesOut)
def update_series(series_id: uuid.UUID, body: SeriesPatch, user: CurrentUser, db: DB) -> SeriesOut:
    s, m = _manage_series(db, series_id, user)
    if s.ended_at:
        raise HTTPException(409, "This series has ended")
    changes = body.model_dump(exclude_unset=True)
    if "every_weeks" in changes and changes["every_weeks"] and changes["every_weeks"] != s.every_weeks:
        # Re-anchor on the latest adventure so the new rhythm starts from there.
        latest = latest_in(db, s)
        if latest and latest.starts_at:
            s.anchor_local = to_local(latest.starts_at, m.campaign.timezone)
        else:
            s.anchor_local = occurrence_local(s, s.next_index - 1).strftime("%Y-%m-%dT%H:%M")
        s.next_index = 1
    for k, v in changes.items():
        if v is None and k in ("every_weeks", "post_days_before", "paused", "skip_dates"):
            continue
        setattr(s, k, v)
    audit(db, "series.update", actor_id=user.id, campaign_id=s.campaign_id, target_type="adventure_series",
          target_id=s.id, fields=sorted(changes))
    run_series(db, s.campaign_id)
    _done(db, s.campaign_id)
    return _series_out(db, s, m)


@router.delete("/series/{series_id}", response_model=SeriesOut)
def stop_series(series_id: uuid.UUID, user: CurrentUser, db: DB) -> SeriesOut:
    """Stop repeating. Adventures already posted stay as they are."""
    s, m = _manage_series(db, series_id, user)
    s.ended_at = s.ended_at or utcnow()
    audit(db, "series.stop", actor_id=user.id, campaign_id=s.campaign_id, target_type="adventure_series", target_id=s.id)
    _done(db, s.campaign_id)
    return _series_out(db, s, m)


# ---- time polls ---------------------------------------------------------------------------------


class PollIn(BaseModel):
    options_local: list[str] = Field(min_length=2, max_length=8)
    closes_at_local: str | None = None
    title: str | None = Field(None, max_length=160)
    note: str = Field("", max_length=2000)


class VoteIn(BaseModel):
    choices: list[int] = Field(default_factory=list, max_length=8)
    note: str = Field("", max_length=200)


class CloseIn(BaseModel):
    choice: int
    publish: bool = True


class PollOption(BaseModel):
    index: int
    at: datetime
    at_local: str
    votes: int
    voters: list[str]
    usually_free: int


class PollOut(BaseModel):
    id: uuid.UUID
    campaign_id: uuid.UUID
    adventure_id: uuid.UUID
    title: str
    note: str
    timezone: str
    options: list[PollOption]
    closes_at: datetime | None
    voting_open: bool
    status: str
    chosen: int | None
    respondents: int
    my_choices: list[int] | None
    can_manage: bool


def _poll_out(db: Session, polls: list[TimePoll], m: Membership) -> list[PollOut]:
    if not polls:
        return []
    tz = m.campaign.timezone
    votes = list(db.scalars(select(TimePollVote).where(TimePollVote.poll_id.in_([p.id for p in polls]))))
    names = {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_({v.user_id for v in votes})))} if votes else {}
    heat = [0] * 168
    for r in db.scalars(select(Availability).where(Availability.campaign_id == m.campaign.id)):
        for slot in r.slots or []:
            if 0 <= slot < 168:
                heat[slot] += 1
    advs = {a.id: a for a in db.scalars(select(Adventure).where(Adventure.id.in_([p.adventure_id for p in polls])))}
    now = utcnow()
    out = []
    for p in polls:
        pv = [v for v in votes if v.poll_id == p.id]
        opts = []
        for i, iso in enumerate(p.options):
            at = datetime.fromisoformat(iso)
            local = at.astimezone(ZoneInfo(tz))
            who = [v for v in pv if i in (v.choices or [])]
            opts.append(PollOption(index=i, at=at, at_local=local.strftime("%Y-%m-%dT%H:%M"), votes=len(who),
                                   voters=sorted(names.get(v.user_id, "?") for v in who),
                                   usually_free=heat[local.weekday() * 24 + local.hour]))
        mine = next((v for v in pv if v.user_id == m.user.id), None)
        adv = advs.get(p.adventure_id)
        out.append(PollOut(
            id=p.id, campaign_id=p.campaign_id, adventure_id=p.adventure_id, title=p.title, note=p.note, timezone=tz,
            options=opts, closes_at=p.closes_at,
            voting_open=p.status == "open" and (p.closes_at is None or p.closes_at > now), status=p.status,
            chosen=p.chosen, respondents=len(pv), my_choices=list(mine.choices) if mine else None,
            can_manage=bool(adv) and (m.is_admin or (m.is_dm and adv.dm_id == m.user.id)),
        ))
    return out


def _load_poll(db: Session, poll_id: uuid.UUID, user: User) -> tuple[TimePoll, Membership]:
    p = db.get(TimePoll, poll_id)
    if p is None:
        raise HTTPException(404, "Poll not found")
    return p, get_membership(db, p.campaign_id, user)


def _manage_poll(db: Session, poll_id: uuid.UUID, user: User) -> tuple[TimePoll, Adventure, Membership]:
    p, m = _load_poll(db, poll_id, user)
    adv = db.get(Adventure, p.adventure_id)
    if not (m.is_admin or (m.is_dm and adv.dm_id == user.id)):
        raise HTTPException(403, "Only the adventure's DM or a campaign admin can do that")
    db.refresh(p, with_for_update=True)
    return p, adv, m


@router.post("/adventures/{adv_id}/time-poll", response_model=PollOut, status_code=201)
def create_poll(adv_id: uuid.UUID, body: PollIn, user: CurrentUser, db: DB) -> PollOut:
    """Ask players which of a few times suits them. Players see only the poll's title and note, not the
    draft itself. Starting a new poll for the same adventure cancels the old one."""
    adv = db.get(Adventure, adv_id)
    if adv is None:
        raise HTTPException(404, "Adventure not found")
    m = get_membership(db, adv.campaign_id, user)
    if not (m.is_admin or (m.is_dm and adv.dm_id == user.id)):
        raise HTTPException(403, "Only this adventure's DM or a campaign admin can do that")
    if adv.status != AdventureStatus.draft.value:
        raise HTTPException(409, "Polls are for draft adventures; this one is already posted")
    tz = m.campaign.timezone
    times = sorted({parse_local(o, tz) for o in body.options_local})
    if len(times) < 2:
        raise HTTPException(422, "Offer at least two different times")
    if times[0] <= utcnow():
        raise HTTPException(422, "Every option must be in the future")
    closes = parse_local(body.closes_at_local, tz) if body.closes_at_local else None
    if closes and closes <= utcnow():
        raise HTTPException(422, "The poll would close in the past")
    for old in db.scalars(select(TimePoll).where(TimePoll.adventure_id == adv.id, TimePoll.status == "open")):
        old.status = "cancelled"
    p = TimePoll(campaign_id=adv.campaign_id, adventure_id=adv.id, created_by_id=user.id,
                 title=(body.title or adv.title).strip() or adv.title, note=body.note,
                 options=[t.isoformat() for t in times], closes_at=closes, status="open")
    db.add(p)
    db.flush()
    players = db.scalars(select(CampaignMember.user_id).where(
        CampaignMember.campaign_id == adv.campaign_id, CampaignMember.user_id != user.id))
    for uid in players:
        notify(db, uid, adv.campaign_id, "poll.new", f"When could you play “{p.title}”? Pick the times that suit you.",
               f"/c/{adv.campaign_id}/adventures?tab=polls", poll_id=p.id)
    audit(db, "poll.create", actor_id=user.id, campaign_id=adv.campaign_id, target_type="time_poll", target_id=p.id,
          adventure=adv.id, options=len(times))
    _done(db, adv.campaign_id)
    return _poll_out(db, [p], m)[0]


@router.get("/campaigns/{campaign_id}/time-polls", response_model=list[PollOut])
def list_polls(campaign_id: uuid.UUID, user: CurrentUser, db: DB, status: str = "open") -> list[PollOut]:
    m = get_membership(db, campaign_id, user)
    stmt = select(TimePoll).where(TimePoll.campaign_id == campaign_id)
    if status != "all":
        stmt = stmt.where(TimePoll.status == status)
    return _poll_out(db, list(db.scalars(stmt.order_by(TimePoll.created_at.desc()).limit(50))), m)


@router.get("/time-polls/{poll_id}", response_model=PollOut)
def get_poll(poll_id: uuid.UUID, user: CurrentUser, db: DB) -> PollOut:
    p, m = _load_poll(db, poll_id, user)
    return _poll_out(db, [p], m)[0]


@router.put("/time-polls/{poll_id}/vote", response_model=PollOut)
def vote(poll_id: uuid.UUID, body: VoteIn, user: CurrentUser, db: DB) -> PollOut:
    """Your answer: the options you can make (none = can't make any). Sending again replaces it."""
    p, m = _load_poll(db, poll_id, user)
    if p.status != "open" or (p.closes_at and p.closes_at <= utcnow()):
        raise HTTPException(409, "Voting has closed")
    choices = sorted(set(body.choices))
    if any(c < 0 or c >= len(p.options) for c in choices):
        raise HTTPException(422, "Unknown option")
    stmt = pg_insert(TimePollVote).values(id=uuid.uuid4(), poll_id=p.id, user_id=user.id, choices=choices,
                                          note=body.note, created_at=utcnow(), updated_at=utcnow())
    db.execute(stmt.on_conflict_do_update(constraint="uq_time_poll_votes_poll_user",
                                          set_={"choices": choices, "note": body.note, "updated_at": utcnow()}))
    db.commit()
    publish(p.campaign_id, "adventures.updated")
    return _poll_out(db, [p], m)[0]


@router.post("/time-polls/{poll_id}/close", response_model=PollOut)
def close_poll(poll_id: uuid.UUID, body: CloseIn, user: CurrentUser, db: DB) -> PollOut:
    """Pick the winning time: it becomes the adventure's start, and (by default) the adventure opens."""
    p, adv, m = _manage_poll(db, poll_id, user)
    if p.status != "open":
        raise HTTPException(409, "This poll is already closed")
    if not 0 <= body.choice < len(p.options):
        raise HTTPException(422, "Unknown option")
    db.refresh(adv, with_for_update=True)
    at = datetime.fromisoformat(p.options[body.choice])
    p.status, p.chosen = "closed", body.choice
    if adv.status == AdventureStatus.draft.value:
        adv.starts_at, adv.reminded_at = at, None
        if body.publish:
            adv.status, adv.published_at, adv.publish_at = AdventureStatus.open.value, utcnow(), None
            announce_open(db, adv)
    local = at.astimezone(ZoneInfo(m.campaign.timezone)).strftime("%a %d %b, %H:%M")
    for v in db.scalars(select(TimePollVote).where(TimePollVote.poll_id == p.id)):
        if v.user_id == user.id:
            continue
        can = body.choice in (v.choices or [])
        text = f"“{p.title}” is set for {local} ({m.campaign.timezone})." + (
            " You said that works: sign up while there are seats." if can and adv.status == AdventureStatus.open.value
            else "")
        notify(db, v.user_id, p.campaign_id, "poll.closed", text, adventure_link(adv), adventure_id=adv.id)
    audit(db, "poll.close", actor_id=user.id, campaign_id=p.campaign_id, target_type="time_poll", target_id=p.id,
          choice=body.choice, published=adv.status == AdventureStatus.open.value)
    enqueue(db, adv.campaign_id, "adventure", adv.id)
    _done(db, p.campaign_id)
    return _poll_out(db, [p], m)[0]


@router.delete("/time-polls/{poll_id}", response_model=PollOut)
def cancel_poll(poll_id: uuid.UUID, user: CurrentUser, db: DB) -> PollOut:
    p, _adv, m = _manage_poll(db, poll_id, user)
    if p.status == "open":
        p.status = "cancelled"
        audit(db, "poll.cancel", actor_id=user.id, campaign_id=p.campaign_id, target_type="time_poll", target_id=p.id)
    _done(db, p.campaign_id)
    return _poll_out(db, [p], m)[0]
