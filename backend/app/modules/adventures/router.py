import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, or_, select, type_coerce
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, Membership, get_membership, require
from app.core.events import publish
from app.modules.adventures.attributes import apply_filters, check_values, defs_for, visible_values
from app.modules.adventures.models import (
    ACTIVE_SIGNUP,
    Adventure,
    AdventureStatus,
    Availability,
    Signup,
    SignupStatus,
)
from app.modules.adventures.schemas import (
    AdventureIn,
    AdventureOut,
    AdventurePatch,
    AvailabilityIn,
    AvailabilityOut,
    CancelIn,
    CompleteIn,
    DecideIn,
    Fairness,
    LogIn,
    PrereqOut,
    PublishIn,
    SignupIn,
    SignupOut,
)
from app.modules.adventures.service import (
    adventure_link,
    announce_open,
    check_conflict,
    confirmed_count,
    copy_of,
    counts,
    fairness,
    fill_seats,
    parse_local,
    publish_due,
    seat_or_waitlist,
    state,
    to_local,
    waitlist,
)
from app.modules.campaigns.models import CampaignMember, Role
from app.modules.characters.models import Character, CharacterStatus
from app.modules.characters.progress import levels
from app.modules.discord.outbox import enqueue
from app.modules.factions.service import rep_out, unmet_requirements, validate_reqs
from app.modules.hubs.gating import evaluate, players_can_see, validate_prereqs, visible_ids
from app.modules.hubs.models import Hub
from app.modules.maps.models import HexCell, HexMap
from app.modules.notifications.service import flush_events, notify
from app.modules.safety.service import my_limits
from app.modules.users.models import User
from app.modules.worldcal import calendar as wc
from app.modules.worldcal.router import advance_after_session

router = APIRouter(tags=["adventures"])

LIVE = (AdventureStatus.open.value,)


def _can_manage(adv: Adventure, m: Membership) -> bool:
    return m.is_admin or (m.is_dm and adv.dm_id == m.user.id)


def _visible(db: Session, adv: Adventure, m: Membership) -> bool:
    """Drafts are DM-only; hub-gated adventures stay hidden from players until unlocked."""
    return adv.id in visible_ids(db, [adv], m.user.id, m.is_dm)


def _load(db: Session, adv_id: uuid.UUID, user: User) -> tuple[Adventure, Membership]:
    adv = db.get(Adventure, adv_id)
    if adv is None:
        raise HTTPException(404, "Adventure not found")
    publish_due(db, adv.campaign_id)
    m = get_membership(db, adv.campaign_id, user)
    if not _visible(db, adv, m):
        raise HTTPException(404, "Adventure not found")
    return adv, m


def _lock(db: Session, adv: Adventure) -> None:
    """Serialise seat changes on one adventure: without this, simultaneous signups all see a free seat."""
    db.refresh(adv, with_for_update=True)


def _manage(db: Session, adv_id: uuid.UUID, user: User) -> tuple[Adventure, Membership]:
    adv, m = _load(db, adv_id, user)
    _lock(db, adv)
    if not _can_manage(adv, m):
        raise HTTPException(403, "Only this adventure's DM or a campaign admin can do that")
    return adv, m


def _check_dm(db: Session, campaign_id: uuid.UUID, user_id: uuid.UUID) -> None:
    role = db.scalar(select(CampaignMember.role).filter_by(campaign_id=campaign_id, user_id=user_id))
    if role not in (Role.dm.value, Role.admin.value):
        raise HTTPException(422, "The adventure's DM must be a DM in this campaign")


def _check_hub(db: Session, campaign_id: uuid.UUID, hub_id: uuid.UUID | None) -> None:
    if hub_id is not None and db.scalar(
        select(Hub.id).where(Hub.id == hub_id, Hub.campaign_id == campaign_id)
    ) is None:
        raise HTTPException(422, "Unknown hub")


def _check_hex(db: Session, campaign_id: uuid.UUID, hex_id: uuid.UUID | None) -> None:
    if hex_id is None:
        return
    ok = db.scalar(select(HexCell.id).join(HexMap, HexMap.id == HexCell.map_id)
                   .where(HexCell.id == hex_id, HexMap.campaign_id == campaign_id))
    if ok is None:
        raise HTTPException(422, "Unknown starting hex")


class _Lookups:
    """Characters, players and XP for a batch of signups, fetched in a few queries."""

    def __init__(self, db: Session, signups: list[Signup]):
        ids = {s.character_id for s in signups}
        self.chars = {c.id: c for c in db.scalars(select(Character).where(Character.id.in_(ids)))} if ids else {}
        uids = {s.user_id for s in signups}
        self.users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(uids)))} if uids else {}


def _signup_out(
    db: Session, adv: Adventure, m: Membership, signups: list[Signup], *, with_fairness: bool,
    lookups: _Lookups | None = None,
) -> list[SignupOut]:
    if not signups:
        return []
    lk = lookups or _Lookups(db, signups)
    chars, users = lk.chars, lk.users
    lv = levels(db, m.campaign, list(chars.values()))
    fair = fairness(db, adv.campaign_id, {s.user_id for s in signups}) if with_fairness else {}
    needs_order = any(s.status == SignupStatus.waitlisted.value for s in signups)
    order = {s.id: i + 1 for i, s in enumerate(waitlist(db, adv))} if needs_order else {}
    manage = _can_manage(adv, m)
    out = []
    for s in signups:
        ch = chars[s.character_id]
        out.append(SignupOut(
            id=s.id, user_id=s.user_id, user_name=users[s.user_id].display_name, character_id=ch.id,
            character_name=ch.name, character_level=lv[ch.id], portrait_id=ch.portrait_id,
            status=s.status, note=s.note, queued_at=s.queued_at, waitlist_position=order.get(s.id),
            fairness=Fairness(**fair[s.user_id]) if with_fairness else None,
            can_withdraw=(s.user_id == m.user.id or manage) and s.status in ACTIVE_SIGNUP,
            can_decide=manage and s.status == SignupStatus.pending.value,
        ))
    return out


def _out(db: Session, m: Membership, advs: list[Adventure], *, detail: bool = False) -> list[AdventureOut]:
    tz = m.campaign.timezone
    n = counts(db, [a.id for a in advs])
    dms = {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_({a.dm_id for a in advs if a.dm_id})))}
    hexes = {h.id: h.label for h in db.scalars(select(HexCell).where(HexCell.id.in_({a.start_hex_id for a in advs if a.start_hex_id})))}
    mine = {s.adventure_id: s for s in db.scalars(select(Signup).where(
        Signup.adventure_id.in_([a.id for a in advs]), Signup.user_id == m.user.id,
        Signup.status.in_((*ACTIVE_SIGNUP, SignupStatus.attended.value, SignupStatus.no_show.value)),
    ))}
    mine_lookups = _Lookups(db, list(mine.values()))
    gates = evaluate(db, advs)
    hub_ids = {a.hub_id for a in advs if a.hub_id}
    hub_names = {h.id: h.name for h in db.scalars(select(Hub).where(Hub.id.in_(hub_ids)))} if hub_ids else {}
    field_defs = defs_for(db, m.campaign.id)
    my_lines = {x.casefold() for x in my_limits(db, m.campaign.id, m.user.id).get("lines", [])}
    out = []
    for a in advs:
        c = n[a.id]
        my = mine.get(a.id)
        signups = None
        if detail:
            rows = list(db.scalars(select(Signup).where(Signup.adventure_id == a.id).order_by(Signup.queued_at)))
            visible = [s for s in rows if s.status not in (SignupStatus.withdrawn.value, SignupStatus.rejected.value)]
            signups = _signup_out(db, a, m, visible, with_fairness=m.is_dm)
        out.append(AdventureOut(
            id=a.id, campaign_id=a.campaign_id, dm_id=a.dm_id, dm_name=dms.get(a.dm_id) if a.dm_id else None,
            title=a.title, summary=a.summary, starts_at=a.starts_at, starts_at_local=to_local(a.starts_at, tz),
            ends_at=a.starts_at + timedelta(minutes=a.duration_minutes) if a.starts_at else None, timezone=tz,
            duration_minutes=a.duration_minutes, min_players=a.min_players, max_players=a.max_players,
            level_min=a.level_min, level_max=a.level_max, start_hex_id=a.start_hex_id,
            start_hex_label=hexes.get(a.start_hex_id) if a.start_hex_id else None, destination=a.destination,
            vtt_url=a.vtt_url if (m.is_dm or my) else "", tags=a.tags or [],
            attributes=visible_values(a.attributes, field_defs, m.is_dm), status=a.status,
            state=state(a, c.get("confirmed", 0)), publish_at=a.publish_at, signup_mode=a.signup_mode,
            cancelled_reason=a.cancelled_reason, confirmed=c.get("confirmed", 0),
            waitlisted=c.get("waitlisted", 0), pending=c.get("pending", 0),
            my_signup=_signup_out(db, a, m, [my], with_fairness=False, lookups=mine_lookups)[0] if my else None,
            signups=signups, can_manage=_can_manage(a, m),
            hub_id=a.hub_id, hub_name=hub_names.get(a.hub_id) if a.hub_id else None,
            prerequisites=[PrereqOut(kind=g.kind, id=g.id, label=g.label, met=g.met) for g in gates[a.id]]
            if m.is_dm else [],
            gate_override=a.gate_override if m.is_dm else False,
            visible_to_players=players_can_see(a, gates[a.id]),
            series_id=a.series_id, content_notes=a.content_notes or [],
            rep_requirements=rep_out(db, a.rep_requirements, m.is_dm),
            world_day=a.world_day, world_date=wc.label(m.campaign.world_calendar, a.world_day),
            my_line_matches=[n for n in (a.content_notes or []) if n.casefold() in my_lines],
        ))
    return out


def _commit(db: Session, adv: Adventure) -> None:
    enqueue(db, adv.campaign_id, "adventure", adv.id)
    db.commit()
    flush_events(db)
    publish(adv.campaign_id, "adventures.updated", adventure_id=adv.id)


# ---- adventures -------------------------------------------------------------


@router.get("/campaigns/{campaign_id}/adventures", response_model=list[AdventureOut])
def list_adventures(
    campaign_id: uuid.UUID, user: CurrentUser, db: DB, when: str = "upcoming", dm_id: uuid.UUID | None = None,
    tag: str | None = None, level: int | None = None, state_filter: str | None = None, q: str | None = None,
    limit: int = 100, hub_id: uuid.UUID | None = None, avoid_my_lines: bool = False,
    attr: Annotated[list[str] | None, Query(description="Typed field filters: key:value, key:>=n or key:<=n")] = None,
) -> list[AdventureOut]:
    m = get_membership(db, campaign_id, user)
    publish_due(db, campaign_id)
    stmt = select(Adventure).where(Adventure.campaign_id == campaign_id)
    if not m.is_dm:
        stmt = stmt.where(Adventure.status != AdventureStatus.draft.value)
    now = utcnow()
    if when == "upcoming":
        stmt = stmt.where(
            Adventure.status.in_((AdventureStatus.draft.value, AdventureStatus.open.value)),
            or_(Adventure.starts_at.is_(None), Adventure.starts_at >= now - timedelta(hours=12)),
        ).order_by(Adventure.starts_at.asc().nulls_last())
    elif when == "past":
        stmt = stmt.where(or_(
            Adventure.status.in_((AdventureStatus.completed.value, AdventureStatus.cancelled.value)),
            Adventure.starts_at < now - timedelta(hours=12),
        )).order_by(Adventure.starts_at.desc().nulls_last())
    else:
        stmt = stmt.order_by(Adventure.starts_at.desc().nulls_last())
    if dm_id:
        stmt = stmt.where(Adventure.dm_id == dm_id)
    if hub_id:
        stmt = stmt.where(Adventure.hub_id == hub_id)
    if level:
        stmt = stmt.where(Adventure.level_min <= level, Adventure.level_max >= level)
    if q:
        stmt = stmt.where(Adventure.title.ilike(f"%{q.strip()[:80]}%"))
    if tag:
        stmt = stmt.where(type_coerce(Adventure.tags, JSONB).contains([tag]))
    if attr:
        stmt = apply_filters(stmt, attr, defs_for(db, campaign_id), m.is_dm)

    if state_filter:
        stmt = _where_state(stmt, state_filter, now)
    limit = min(max(limit, 1), 300)
    lines = {x.casefold() for x in my_limits(db, campaign_id, user.id).get("lines", [])} if avoid_my_lines else set()
    if m.is_dm and not lines:
        advs = list(db.scalars(stmt.limit(limit)))
    else:
        # Gating and lines are checked in Python, so filter before applying the limit.
        rows = list(db.scalars(stmt.limit(2000)))
        seen = {a.id for a in rows} if m.is_dm else visible_ids(db, rows, user.id, False)
        advs = [a for a in rows if a.id in seen
                and not any(n.casefold() in lines for n in (a.content_notes or []))][:limit]
    return _out(db, m, advs)


def _where_state(stmt, state_filter: str, now):
    """SQL version of service.state(), so filters apply before the row limit."""
    seats = (
        select(func.count()).select_from(Signup)
        .where(Signup.adventure_id == Adventure.id, Signup.status == SignupStatus.confirmed.value)
        .scalar_subquery()
    )
    draft = Adventure.status == AdventureStatus.draft.value
    is_open = Adventure.status == AdventureStatus.open.value
    match state_filter:
        case "scheduled":
            return stmt.where(draft, Adventure.publish_at.is_not(None), Adventure.publish_at > now)
        case "draft":
            return stmt.where(draft, or_(Adventure.publish_at.is_(None), Adventure.publish_at <= now))
        case "full":
            return stmt.where(is_open, seats >= Adventure.max_players)
        case "open":
            return stmt.where(is_open, seats < Adventure.max_players)
        case _:
            return stmt.where(Adventure.status == state_filter)


@router.get("/adventures/{adv_id}", response_model=AdventureOut)
def get_adventure(adv_id: uuid.UUID, user: CurrentUser, db: DB) -> AdventureOut:
    adv, m = _load(db, adv_id, user)
    return _out(db, m, [adv], detail=True)[0]


def _apply_publish(adv: Adventure, body: AdventureIn, tz: str) -> None:
    if body.publish == "now":
        adv.status, adv.published_at, adv.publish_at = AdventureStatus.open.value, utcnow(), None
    elif body.publish == "schedule":
        adv.publish_at = parse_local(body.publish_at_local or "", tz)


@router.post("/campaigns/{campaign_id}/adventures", response_model=AdventureOut, status_code=201)
def create_adventure(campaign_id: uuid.UUID, body: AdventureIn, user: CurrentUser, db: DB) -> AdventureOut:
    m = get_membership(db, campaign_id, user)
    require(m, Role.dm)
    dm_id = user.id
    if body.dm_id and body.dm_id != user.id:
        require(m, Role.admin)
        _check_dm(db, campaign_id, body.dm_id)
        dm_id = body.dm_id
    _check_hex(db, campaign_id, body.start_hex_id)
    _check_hub(db, campaign_id, body.hub_id)
    prereqs = validate_prereqs(db, campaign_id, [p.model_dump() for p in body.prerequisites])
    tz = m.campaign.timezone
    data = body.model_dump(exclude={"starts_at_local", "publish", "publish_at_local", "dm_id", "signup_mode",
                                    "prerequisites", "attributes", "rep_requirements"})
    data["rep_requirements"] = validate_reqs(db, campaign_id, [r.model_dump() for r in body.rep_requirements])
    attrs = check_values(db, campaign_id, body.attributes, creating=True)
    adv = Adventure(
        campaign_id=campaign_id, dm_id=dm_id, **data, prerequisites=prereqs, attributes=attrs,
        starts_at=parse_local(body.starts_at_local, tz) if body.starts_at_local else None,
        signup_mode=body.signup_mode or ("approval" if m.campaign.signup_requires_approval else "auto"),
        status=AdventureStatus.draft.value,
    )
    _apply_publish(adv, body, tz)
    db.add(adv)
    db.flush()
    if adv.status == AdventureStatus.open.value:
        announce_open(db, adv)
    audit(db, "adventure.create", actor_id=user.id, campaign_id=campaign_id, target_type="adventure",
          target_id=adv.id, title=adv.title, status=adv.status)
    _commit(db, adv)
    return _out(db, m, [adv], detail=True)[0]


@router.patch("/adventures/{adv_id}", response_model=AdventureOut)
def update_adventure(adv_id: uuid.UUID, body: AdventurePatch, user: CurrentUser, db: DB) -> AdventureOut:
    adv, m = _manage(db, adv_id, user)
    if adv.status in (AdventureStatus.completed.value, AdventureStatus.cancelled.value):
        raise HTTPException(409, "This adventure is finished")
    changes = body.model_dump(exclude_unset=True)
    if "dm_id" in changes:
        require(m, Role.admin)
        if changes["dm_id"]:
            _check_dm(db, adv.campaign_id, changes["dm_id"])
    if "start_hex_id" in changes:
        _check_hex(db, adv.campaign_id, changes["start_hex_id"])
    if "hub_id" in changes:
        _check_hub(db, adv.campaign_id, changes["hub_id"])
    if "prerequisites" in changes:
        changes["prerequisites"] = validate_prereqs(db, adv.campaign_id, changes["prerequisites"] or [])
    if "rep_requirements" in changes:
        changes["rep_requirements"] = validate_reqs(db, adv.campaign_id, changes["rep_requirements"] or [])
    if changes.get("gate_override") is None:
        changes.pop("gate_override", None)
    if "attributes" in changes:
        changes["attributes"] = check_values(db, adv.campaign_id, changes["attributes"] or {},
                                             existing=adv.attributes)
    old_start = adv.starts_at
    if "starts_at_local" in changes:
        local = changes.pop("starts_at_local")
        adv.starts_at = parse_local(local, m.campaign.timezone) if local else None
        if adv.starts_at != old_start:
            adv.reminded_at = None
    for k, v in changes.items():
        setattr(adv, k, v)
    if adv.min_players > adv.max_players or adv.level_min > adv.level_max:
        raise HTTPException(422, "Minimums can't exceed maximums")
    if "max_players" in changes and adv.status == AdventureStatus.open.value:
        confirmed = confirmed_count(db, adv)
        if adv.max_players < confirmed:
            raise HTTPException(
                409, f"{confirmed} players are already confirmed; remove some before lowering the seats to "
                     f"{adv.max_players}")
    if changes.get("signup_mode") == "auto":
        # Nobody is left waiting on a DM decision that no longer exists.
        for s in db.scalars(select(Signup).where(
            Signup.adventure_id == adv.id, Signup.status == SignupStatus.pending.value
        ).order_by(Signup.queued_at)):
            seat_or_waitlist(db, adv, s)
    fill_seats(db, adv)  # more seats may have opened
    if adv.status == AdventureStatus.open.value and old_start != adv.starts_at:
        for s in db.scalars(select(Signup).where(Signup.adventure_id == adv.id, Signup.status.in_(ACTIVE_SIGNUP))):
            notify(db, s.user_id, adv.campaign_id, "adventure.rescheduled",
                   f"“{adv.title}” has a new time.", adventure_link(adv), adventure_id=adv.id)
    if adv.status == AdventureStatus.open.value:
        announce_open(db, adv)  # no-op unless this change just unlocked it for players
    audit(db, "adventure.update", actor_id=user.id, campaign_id=adv.campaign_id, target_type="adventure",
          target_id=adv.id, fields=sorted(body.model_dump(exclude_unset=True)))
    _commit(db, adv)
    return _out(db, m, [adv], detail=True)[0]


@router.post("/adventures/{adv_id}/publish", response_model=AdventureOut)
def publish_adventure(adv_id: uuid.UUID, body: PublishIn, user: CurrentUser, db: DB) -> AdventureOut:
    adv, m = _manage(db, adv_id, user)
    if adv.status != AdventureStatus.draft.value:
        raise HTTPException(409, "Only drafts can be published")
    if body.at_local:
        adv.publish_at = parse_local(body.at_local, m.campaign.timezone)
    else:
        adv.status, adv.published_at, adv.publish_at = AdventureStatus.open.value, utcnow(), None
        announce_open(db, adv)
    audit(db, "adventure.publish", actor_id=user.id, campaign_id=adv.campaign_id, target_type="adventure",
          target_id=adv.id, at=str(adv.publish_at or "now"))
    _commit(db, adv)
    publish_due(db, adv.campaign_id)
    return _out(db, m, [adv], detail=True)[0]


@router.post("/adventures/{adv_id}/cancel", response_model=AdventureOut)
def cancel_adventure(adv_id: uuid.UUID, body: CancelIn, user: CurrentUser, db: DB) -> AdventureOut:
    adv, m = _manage(db, adv_id, user)
    if adv.status in (AdventureStatus.completed.value, AdventureStatus.cancelled.value):
        raise HTTPException(409, "This adventure is already finished")
    adv.status, adv.cancelled_reason = AdventureStatus.cancelled.value, body.reason
    for s in db.scalars(select(Signup).where(Signup.adventure_id == adv.id, Signup.status.in_(ACTIVE_SIGNUP))):
        notify(db, s.user_id, adv.campaign_id, "adventure.cancelled",
               f"“{adv.title}” was cancelled." + (f" {body.reason}" if body.reason else ""),
               adventure_link(adv), adventure_id=adv.id)
    audit(db, "adventure.cancel", actor_id=user.id, campaign_id=adv.campaign_id, target_type="adventure",
          target_id=adv.id, reason=body.reason)
    _commit(db, adv)
    return _out(db, m, [adv], detail=True)[0]


@router.post("/adventures/{adv_id}/complete", response_model=AdventureOut)
def complete_adventure(adv_id: uuid.UUID, body: CompleteIn, user: CurrentUser, db: DB) -> AdventureOut:
    """Close the adventure and record who attended. Pending and waitlisted signups are dropped."""
    adv, m = _manage(db, adv_id, user)
    if adv.status != AdventureStatus.open.value:
        raise HTTPException(409, "Only open adventures can be completed")
    now = utcnow()
    for s in db.scalars(select(Signup).where(Signup.adventure_id == adv.id, Signup.status.in_(ACTIVE_SIGNUP))):
        if s.status == SignupStatus.confirmed.value:
            s.status = body.attendance.get(s.id, "attended")
        else:
            s.status = SignupStatus.withdrawn.value
        s.decided_at = now
    adv.status, adv.completed_at = AdventureStatus.completed.value, now
    cal = m.campaign.world_calendar
    if adv.world_day is None:
        adv.world_day = wc.today(cal, m.campaign.timezone, at=adv.starts_at if cal.get("pace") == "real" else None)
    advance_after_session(m.campaign, body.world_days)
    audit(db, "adventure.complete", actor_id=user.id, campaign_id=adv.campaign_id, target_type="adventure",
          target_id=adv.id)
    _commit(db, adv)
    return _out(db, m, [adv], detail=True)[0]


@router.post("/adventures/{adv_id}/clone", response_model=AdventureOut, status_code=201)
def clone_adventure(adv_id: uuid.UUID, user: CurrentUser, db: DB) -> AdventureOut:
    src, m = _load(db, adv_id, user)
    require(m, Role.dm)
    copy = copy_of(src, dm_id=user.id, status=AdventureStatus.draft.value)
    db.add(copy)
    db.flush()
    audit(db, "adventure.clone", actor_id=user.id, campaign_id=src.campaign_id, target_type="adventure",
          target_id=copy.id, source=src.id)
    _commit(db, copy)
    return _out(db, m, [copy], detail=True)[0]


@router.post("/campaigns/{campaign_id}/adventures/log", response_model=AdventureOut, status_code=201)
def log_past_session(campaign_id: uuid.UUID, body: LogIn, user: CurrentUser, db: DB) -> AdventureOut:
    m = get_membership(db, campaign_id, user)
    require(m, Role.dm)
    if not body.starts_at_local:
        raise HTTPException(422, "When did it happen?")
    chars = list(db.scalars(select(Character).where(
        Character.id.in_(body.character_ids), Character.campaign_id == campaign_id
    )))
    if len(chars) != len(set(body.character_ids)):
        raise HTTPException(422, "Unknown character")
    if len({c.owner_id for c in chars}) != len(chars):
        raise HTTPException(422, "Only one character per player")
    if body.dm_id and body.dm_id != user.id:
        require(m, Role.admin)
        _check_dm(db, campaign_id, body.dm_id)
    start = parse_local(body.starts_at_local, m.campaign.timezone)
    _check_hub(db, campaign_id, body.hub_id)
    prereqs = validate_prereqs(db, campaign_id, [p.model_dump() for p in body.prerequisites])
    data = body.model_dump(exclude={"starts_at_local", "publish", "publish_at_local", "dm_id", "signup_mode",
                                    "character_ids", "prerequisites", "attributes", "rep_requirements"})
    # Past sessions skip "required" so old logs don't need a value nobody recorded.
    attrs = check_values(db, campaign_id, body.attributes)
    adv = Adventure(campaign_id=campaign_id, dm_id=body.dm_id or user.id, **data, starts_at=start, attributes=attrs,
                    prerequisites=prereqs, status=AdventureStatus.completed.value, completed_at=start,
                    published_at=start, announced_at=start,
                    world_day=wc.today(m.campaign.world_calendar, m.campaign.timezone, at=start)
                    if (m.campaign.world_calendar or {}).get("pace") == "real" else None)
    db.add(adv)
    db.flush()
    for c in chars:
        if c.owner_id is None:
            raise HTTPException(422, f"{c.name} has no player")
        db.add(Signup(adventure_id=adv.id, user_id=c.owner_id, character_id=c.id,
                      status=SignupStatus.attended.value, queued_at=start, decided_at=start))
    audit(db, "adventure.log", actor_id=user.id, campaign_id=campaign_id, target_type="adventure",
          target_id=adv.id, characters=[str(c.id) for c in chars])
    _commit(db, adv)
    return _out(db, m, [adv], detail=True)[0]


# ---- signups ----------------------------------------------------------------


@router.post("/adventures/{adv_id}/signups", response_model=AdventureOut, status_code=201)
def sign_up(adv_id: uuid.UUID, body: SignupIn, user: CurrentUser, db: DB) -> AdventureOut:
    adv, m = _load(db, adv_id, user)
    _lock(db, adv)
    if adv.status != AdventureStatus.open.value:
        raise HTTPException(409, "Signups aren't open for this adventure")
    if adv.dm_id == user.id:
        raise HTTPException(409, "You're running this one")
    ch = db.get(Character, body.character_id)
    if ch is None or ch.campaign_id != adv.campaign_id or ch.owner_id != user.id:
        raise HTTPException(422, "Choose one of your own characters")
    if ch.status != CharacterStatus.active.value:
        raise HTTPException(409, "Only active characters can sign up")
    level = levels(db, m.campaign, [ch])[ch.id]
    if not adv.level_min <= level <= adv.level_max:
        raise HTTPException(409, f"This adventure is for levels {adv.level_min}-{adv.level_max}")
    check_conflict(db, adv, ch.id)
    if unmet := unmet_requirements(db, adv.rep_requirements, ch.id):
        raise HTTPException(409, f"{ch.name} needs " + " and ".join(unmet))
    s = Signup(adventure_id=adv.id, user_id=user.id, character_id=ch.id, note=body.note, queued_at=utcnow(),
               status=SignupStatus.pending.value)
    db.add(s)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "You're already signed up for this adventure") from None
    if adv.signup_mode == "approval":
        notify(db, adv.dm_id, adv.campaign_id, "signup.pending",
               f"{user.display_name} wants to bring {ch.name} to “{adv.title}”.", adventure_link(adv),
               adventure_id=adv.id, signup_id=s.id)
    else:
        seat_or_waitlist(db, adv, s)
    audit(db, "signup.create", actor_id=user.id, campaign_id=adv.campaign_id, target_type="signup",
          target_id=s.id, adventure=adv.id, character=ch.id, status=s.status)
    _commit(db, adv)
    return _out(db, m, [adv], detail=True)[0]


def _load_signup(db: Session, signup_id: uuid.UUID, user: User) -> tuple[Signup, Adventure, Membership]:
    s = db.get(Signup, signup_id)
    if s is None:
        raise HTTPException(404, "Signup not found")
    adv, m = _load(db, s.adventure_id, user)
    _lock(db, adv)
    db.refresh(s)
    return s, adv, m


@router.delete("/signups/{signup_id}", response_model=AdventureOut)
def withdraw(signup_id: uuid.UUID, user: CurrentUser, db: DB) -> AdventureOut:
    s, adv, m = _load_signup(db, signup_id, user)
    if s.user_id != user.id and not _can_manage(adv, m):
        raise HTTPException(403, "You can't withdraw someone else")
    if s.status not in ACTIVE_SIGNUP:
        raise HTTPException(409, "That signup isn't active")
    was = s.status
    s.status, s.decided_at = SignupStatus.withdrawn.value, utcnow()
    if s.user_id != user.id:
        notify(db, s.user_id, adv.campaign_id, "signup.removed",
               f"The DM removed you from “{adv.title}”.", adventure_link(adv), adventure_id=adv.id)
    db.flush()
    promoted = fill_seats(db, adv) if was == SignupStatus.confirmed.value else []
    audit(db, "signup.withdraw", actor_id=user.id, campaign_id=adv.campaign_id, target_type="signup",
          target_id=s.id, was=was, promoted=[str(p.id) for p in promoted])
    _commit(db, adv)
    return _out(db, m, [adv], detail=True)[0]


@router.post("/signups/{signup_id}/decide", response_model=AdventureOut)
def decide(signup_id: uuid.UUID, body: DecideIn, user: CurrentUser, db: DB) -> AdventureOut:
    s, adv, m = _load_signup(db, signup_id, user)
    if not _can_manage(adv, m):
        raise HTTPException(403, "Only this adventure's DM or a campaign admin can do that")
    if s.status != SignupStatus.pending.value:
        raise HTTPException(409, "That signup has already been decided")
    if body.decision == "approve":
        seat_or_waitlist(db, adv, s)
    else:
        s.status, s.decided_at = SignupStatus.rejected.value, utcnow()
        notify(db, s.user_id, adv.campaign_id, "signup.rejected",
               f"Your signup for “{adv.title}” wasn't accepted this time.", adventure_link(adv),
               adventure_id=adv.id)
    audit(db, f"signup.{body.decision}", actor_id=user.id, campaign_id=adv.campaign_id, target_type="signup",
          target_id=s.id, status=s.status)
    _commit(db, adv)
    return _out(db, m, [adv], detail=True)[0]


# ---- availability -----------------------------------------------------------


def _availability(db: Session, m: Membership) -> AvailabilityOut:
    rows = list(db.scalars(select(Availability).where(Availability.campaign_id == m.campaign.id)))
    heat = [0] * 168
    mine: list[int] = []
    for r in rows:
        for slot in r.slots or []:
            heat[slot] += 1
        if r.user_id == m.user.id:
            mine = list(r.slots or [])
    return AvailabilityOut(timezone=m.campaign.timezone, mine=mine, heatmap=heat,
                           respondents=sum(1 for r in rows if r.slots))


@router.get("/campaigns/{campaign_id}/availability", response_model=AvailabilityOut)
def get_availability(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> AvailabilityOut:
    return _availability(db, get_membership(db, campaign_id, user))


@router.put("/campaigns/{campaign_id}/availability", response_model=AvailabilityOut)
def set_availability(campaign_id: uuid.UUID, body: AvailabilityIn, user: CurrentUser, db: DB) -> AvailabilityOut:
    m = get_membership(db, campaign_id, user)
    # Upsert: the grid saves as you click, so two saves can arrive together for a new row.
    stmt = pg_insert(Availability).values(id=uuid.uuid4(), campaign_id=campaign_id, user_id=user.id, slots=body.slots)
    db.execute(stmt.on_conflict_do_update(index_elements=["campaign_id", "user_id"], set_={"slots": body.slots, "updated_at": utcnow()}))
    db.commit()
    return _availability(db, m)
