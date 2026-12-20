"""Catch-up views: what changed since you last looked, since your character last played, or
around one part of the map; a recaps timeline; and a summary of each session.

Everything here is read-only and built from other modules' records. Each section applies the
same visibility rules as its own module (approved chronicle only, revealed hexes on visible maps,
player-visible wiki pages, published adventures, and only your own characters' rewards)."""

import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, Membership, get_membership
from app.modules.adventures.models import Adventure, AdventureStatus, Signup, SignupStatus
from app.modules.catchup.models import CatchupMark
from app.modules.catchup.schemas import (
    AdventureItem,
    ChronicleItem,
    Digest,
    HexItem,
    PartyMember,
    RewardLine,
    SessionItem,
    SessionSummary,
    Timeline,
    TimelineDay,
    WikiItem,
)
from app.modules.characters.models import PUBLIC_STATUSES, Character
from app.modules.hubs.gating import visible_ids
from app.modules.hubs.outcomes import visible_outcomes
from app.modules.journals.models import EntryKind, EntryStatus, JournalEntry, JournalLink
from app.modules.ledger.models import Currency, LedgerEntry
from app.modules.maps.hexgrid import distance
from app.modules.maps.models import HexCell, HexMap, Visibility
from app.modules.users.models import User
from app.modules.wiki.models import PageVisibility, WikiLink, WikiPage
from app.modules.wiki.router import visible_filter as wiki_visible
from app.modules.worldcal import calendar as wc

router = APIRouter(tags=["catch-up"])

DEFAULT_LOOKBACK = timedelta(days=14)
MAX_LOOKBACK = timedelta(days=366)
LIST_LIMIT = 50


class Region:
    def __init__(self, center: HexCell, hex_ids: set[uuid.UUID], label: str):
        self.center, self.hex_ids, self.label = center, hex_ids, label


# ---------------------------------------------------------------- sections

def _names(db: Session, ids: set) -> dict:
    ids = {i for i in ids if i}
    return {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


def _excerpt(text: str, n: int = 280) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


ENTRY_AT = func.coalesce(JournalEntry.reviewed_at, JournalEntry.created_at)


def _chronicle_query(m: Membership):
    """Shared, approved chronicle entries (never drafts, pending notes or DM-only notes)."""
    return select(JournalEntry).where(
        JournalEntry.campaign_id == m.campaign.id,
        JournalEntry.status == EntryStatus.approved.value,
        JournalEntry.kind.in_([EntryKind.recollection.value, EntryKind.official.value]),
    )


def _chronicle_items(db: Session, entries: list[JournalEntry]) -> list[ChronicleItem]:
    names = _names(db, {e.author_id for e in entries})
    adv_links = {}
    if entries:
        adv_links = dict(db.execute(
            select(JournalLink.entry_id, JournalLink.entity_id).where(
                JournalLink.entry_id.in_([e.id for e in entries]), JournalLink.entity_type == "adventure"
            )
        ).all())
    return [
        ChronicleItem(
            id=e.id, kind=e.kind, title=e.title, excerpt=_excerpt(e.body), author_name=names.get(e.author_id),
            session_date=e.session_date, adventure_id=adv_links.get(e.id), at=e.reviewed_at or e.created_at,
        )
        for e in entries
    ]


def _chronicle(db, m, since, until, region: Region | None, exclude_own: bool) -> list[ChronicleItem]:
    q = _chronicle_query(m).where(ENTRY_AT >= since, ENTRY_AT < until)
    if exclude_own:
        q = q.where(or_(JournalEntry.author_id.is_(None), JournalEntry.author_id != m.user.id))
    if region:
        q = q.where(JournalEntry.id.in_(select(JournalLink.entry_id).where(
            JournalLink.entity_type == "hex", JournalLink.entity_id.in_(region.hex_ids)
        )))
    return _chronicle_items(db, list(db.scalars(q.order_by(ENTRY_AT.desc()).limit(LIST_LIMIT))))


def _visible_adventures(m: Membership):
    q = select(Adventure).where(Adventure.campaign_id == m.campaign.id)
    if not m.is_dm:
        q = q.where(Adventure.status != AdventureStatus.draft.value)
    return q


def _seen(db: Session, m: Membership, advs: list[Adventure]) -> list[Adventure]:
    """Adventures the reader may see: drafts are DM-only and hub-gated ones stay hidden until unlocked."""
    ok = visible_ids(db, advs, m.user.id, m.is_dm) if advs else set()
    return [a for a in advs if a.id in ok]


def _session_items(db: Session, m: Membership, advs: list[Adventure]) -> list[SessionItem]:
    if not advs:
        return []
    ids = [a.id for a in advs]
    party_rows = db.execute(
        select(Signup.adventure_id, Character.id, Character.name, Character.status, Character.owner_id)
        .join(Character, Character.id == Signup.character_id)
        .where(Signup.adventure_id.in_(ids), Signup.status == SignupStatus.attended.value)
        .order_by(Character.name)
    ).all()
    users = _names(db, {r.owner_id for r in party_rows} | {a.dm_id for a in advs})
    party: dict[uuid.UUID, list[PartyMember]] = {}
    for adv_id, cid, name, status, owner in party_rows:
        if m.is_dm or status in PUBLIC_STATUSES or owner == m.user.id:
            party.setdefault(adv_id, []).append(PartyMember(character_id=cid, name=name, player_name=users.get(owner)))
    recap_rows = db.execute(
        select(JournalLink.entity_id, JournalEntry.id)
        .join(JournalEntry, JournalEntry.id == JournalLink.entry_id)
        .where(
            JournalLink.entity_type == "adventure", JournalLink.entity_id.in_(ids),
            JournalEntry.id.in_(_chronicle_query(m).with_only_columns(JournalEntry.id)),
        )
    ).all()
    recaps: dict[uuid.UUID, list[uuid.UUID]] = {}
    for adv_id, eid in recap_rows:
        recaps.setdefault(adv_id, []).append(eid)
    return [
        SessionItem(
            id=a.id, title=a.title, summary=_excerpt(a.summary, 400), dm_name=users.get(a.dm_id), starts_at=a.starts_at,
            completed_at=a.completed_at, party=party.get(a.id, []), recap_ids=recaps.get(a.id, []),
            world_date=wc.label(m.campaign.world_calendar, a.world_day),
        )
        for a in advs
    ]


def _sessions(db, m, since, until, region: Region | None) -> list[SessionItem]:
    q = _visible_adventures(m).where(
        Adventure.status == AdventureStatus.completed.value,
        Adventure.completed_at >= since, Adventure.completed_at < until,
    )
    if region:
        q = q.where(Adventure.start_hex_id.in_(region.hex_ids))
    return _session_items(db, m, _seen(db, m, list(db.scalars(q.order_by(Adventure.completed_at.desc()).limit(LIST_LIMIT)))))


def _hex_query(m: Membership):
    q = (
        select(HexCell, HexMap.name)
        .join(HexMap, HexMap.id == HexCell.map_id)
        .where(HexMap.campaign_id == m.campaign.id, HexCell.visibility == Visibility.revealed.value)
    )
    if not m.is_dm:
        q = q.where(HexMap.visible_to_players.is_(True))
    return q


def _hex_item(c: HexCell, map_name: str) -> HexItem:
    return HexItem(id=c.id, map_id=c.map_id, map_name=map_name, q=c.q, r=c.r, label=c.label, revealed_at=c.revealed_at)


def _hexes(db, m, since, until, region: Region | None) -> tuple[list[HexItem], int]:
    q = _hex_query(m).where(HexCell.revealed_at >= since, HexCell.revealed_at < until)
    if region:
        q = q.where(HexCell.id.in_(region.hex_ids))
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    # Named hexes first: "the Sunken Bell" says more than a patch of grassland.
    rows = db.execute(q.order_by((HexCell.label == "").asc(), HexCell.revealed_at.desc()).limit(LIST_LIMIT)).all()
    return [_hex_item(c, name) for c, name in rows], total


def _wiki(db, m, since, until, region: Region | None) -> list[WikiItem]:
    if m.is_dm:
        at = WikiPage.updated_at
        q = select(WikiPage).where(
            WikiPage.campaign_id == m.campaign.id, wiki_visible(m), at >= since, at < until,
            or_(WikiPage.updated_by_id.is_(None), WikiPage.updated_by_id != m.user.id),
        )
    else:
        # Only changes players can see count, so a DM-notes edit never shows up as news.
        at = WikiPage.player_updated_at
        q = select(WikiPage).where(
            WikiPage.campaign_id == m.campaign.id, WikiPage.visibility == PageVisibility.players.value,
            at >= since, at < until,
        )
    if region:
        link_q = select(WikiLink.page_id).where(WikiLink.target_type == "hex", WikiLink.target_id.in_(region.hex_ids))
        if not m.is_dm:
            link_q = link_q.where(WikiLink.dm_only.is_(False))
        q = q.where(WikiPage.id.in_(link_q))
    return [
        WikiItem(id=p.id, title=p.title, page_type=p.page_type, summary=p.summary, is_new=p.created_at >= since,
                 at=getattr(p, at.key))
        for p in db.scalars(q.order_by(at.desc()).limit(LIST_LIMIT))
    ]


def _new_adventures(db, m, since, until, region: Region | None) -> list[AdventureItem]:
    q = select(Adventure).where(
        Adventure.campaign_id == m.campaign.id, Adventure.status == AdventureStatus.open.value,
        Adventure.published_at >= since, Adventure.published_at < until,
    )
    if region:
        q = q.where(Adventure.start_hex_id.in_(region.hex_ids))
    return [
        AdventureItem(id=a.id, title=a.title, starts_at=a.starts_at, published_at=a.published_at)
        for a in _seen(db, m, list(db.scalars(q.order_by(Adventure.starts_at.asc().nulls_last()).limit(LIST_LIMIT))))
    ]


def _rewards(db, character_ids: list[uuid.UUID], since, until, adventure_id: uuid.UUID | None = None) -> list[RewardLine]:
    """Net change per character and currency. Callers pass only characters the reader may see."""
    if not character_ids:
        return []
    q = (
        select(Character.id, Character.name, Currency.name, func.sum(LedgerEntry.amount))
        .join(Character, Character.id == LedgerEntry.character_id)
        .join(Currency, Currency.id == LedgerEntry.currency_id)
        .where(LedgerEntry.character_id.in_(character_ids))
        .group_by(Character.id, Character.name, Currency.name, Currency.position)
        .order_by(Character.name, Currency.position)
    )
    if adventure_id:
        q = q.where(LedgerEntry.adventure_id == adventure_id)
    else:
        q = q.where(LedgerEntry.created_at >= since, LedgerEntry.created_at < until)
    return [
        RewardLine(character_id=cid, character_name=name, currency=cur, amount=amount)
        for cid, name, cur, amount in db.execute(q) if amount
    ]


def _digest(db, m, since, until, scope, label, region=None, reward_chars=None, exclude_own=True) -> Digest:
    hexes, total = _hexes(db, m, since, until, region)
    d = Digest(
        since=since, until=until, scope=scope, scope_label=label,
        sessions=_sessions(db, m, since, until, region),
        chronicle=_chronicle(db, m, since, until, region, exclude_own),
        hexes=hexes, hexes_total=total,
        wiki=_wiki(db, m, since, until, region),
        adventures=_new_adventures(db, m, since, until, region),
        rewards=_rewards(db, reward_chars or [], since, until),
        empty=False,
    )
    d.empty = not (d.sessions or d.chronicle or d.hexes or d.wiki or d.adventures or d.rewards)
    return d


# ---------------------------------------------------------------- endpoints

def _clamp(since: datetime, now: datetime) -> datetime:
    if since.tzinfo is None:
        raise HTTPException(422, "since needs a time zone, e.g. 2026-12-01T00:00:00Z")
    return max(min(since, now), now - MAX_LOOKBACK)


def _region(db: Session, m: Membership, hex_id: uuid.UUID, radius: int) -> Region:
    radius = min(max(radius, 0), 10)
    row = db.execute(_hex_query(m).where(HexCell.id == hex_id)).first() if not m.is_dm else db.execute(
        select(HexCell, HexMap.name).join(HexMap, HexMap.id == HexCell.map_id)
        .where(HexCell.id == hex_id, HexMap.campaign_id == m.campaign.id)
    ).first()
    if row is None:
        raise HTTPException(404, "Hex not found")
    center, map_name = row
    near = db.execute(select(HexCell.id, HexCell.q, HexCell.r).where(
        HexCell.map_id == center.map_id,
        HexCell.q.between(center.q - radius, center.q + radius),
        HexCell.r.between(center.r - radius, center.r + radius),
    )).all()
    ids = {i for i, q, r in near if distance((q, r), (center.q, center.r)) <= radius}
    name = center.label or f"{map_name} {center.q},{center.r}"
    return Region(center, ids, f"Within {radius} hexes of {name}" if radius else name)


@router.get("/campaigns/{campaign_id}/catchup", response_model=Digest)
def campaign_digest(
    campaign_id: uuid.UUID, user: CurrentUser, db: DB, since: datetime | None = None,
    hex_id: uuid.UUID | None = None, radius: int = 3,
) -> Digest:
    """What happened since `since`, by default since you last marked the campaign as read.
    With hex_id, only things tied to hexes within `radius` of it (a region digest)."""
    m = get_membership(db, campaign_id, user)
    now = utcnow()
    if since is None:
        mark = db.scalar(select(CatchupMark.seen_at).where(
            CatchupMark.campaign_id == campaign_id, CatchupMark.user_id == user.id
        ))
        since = mark or now - DEFAULT_LOOKBACK
    since = _clamp(since, now)
    my_chars = list(db.scalars(select(Character.id).where(
        Character.campaign_id == campaign_id, Character.owner_id == user.id
    )))
    if hex_id:
        region = _region(db, m, hex_id, radius)
        return _digest(db, m, since, now, "region", region.label, region=region, exclude_own=False)
    return _digest(db, m, since, now, "campaign", m.campaign.name, reward_chars=my_chars)


class SeenIn(BaseModel):
    at: datetime | None = None


@router.post("/campaigns/{campaign_id}/catchup/seen", status_code=204)
def mark_seen(campaign_id: uuid.UUID, body: SeenIn, user: CurrentUser, db: DB) -> None:
    """Mark everything up to `at` (default now) as read. Pass the digest's `until` so anything
    that arrived while you were reading stays unread."""
    get_membership(db, campaign_id, user)
    now = utcnow()
    at = min(body.at, now) if body.at else now
    stmt = insert(CatchupMark).values(id=uuid.uuid4(), campaign_id=campaign_id, user_id=user.id, seen_at=at)
    db.execute(stmt.on_conflict_do_update(
        constraint="uq_catchup_marks_campaign_user", set_={"seen_at": func.greatest(CatchupMark.seen_at, at)}
    ))
    db.commit()


@router.get("/characters/{char_id}/catchup", response_model=Digest)
def character_digest(char_id: uuid.UUID, user: CurrentUser, db: DB, since: datetime | None = None) -> Digest:
    """What happened since this character last played (or since they were created)."""
    c = db.get(Character, char_id)
    if c is None:
        raise HTTPException(404, "Character not found")
    m = get_membership(db, c.campaign_id, user)
    if not (m.is_dm or c.owner_id == user.id):
        raise HTTPException(404, "Character not found")
    now = utcnow()
    if since is None:
        last = db.scalar(
            select(func.max(Adventure.completed_at))
            .join(Signup, Signup.adventure_id == Adventure.id)
            .where(Signup.character_id == c.id, Signup.status == SignupStatus.attended.value)
        )
        since = last or c.created_at
    since = _clamp(since, now)
    return _digest(db, m, since, now, "character", c.name, reward_chars=[c.id], exclude_own=False)


@router.get("/adventures/{adv_id}/summary", response_model=SessionSummary)
def session_summary(adv_id: uuid.UUID, user: CurrentUser, db: DB) -> SessionSummary:
    """One session at a glance: who went, the recaps written about it, what was revealed around
    it, and the rewards (players see only their own characters' rewards)."""
    adv = db.get(Adventure, adv_id)
    if adv is None:
        raise HTTPException(404, "Adventure not found")
    m = get_membership(db, adv.campaign_id, user)
    if not _seen(db, m, [adv]):
        raise HTTPException(404, "Adventure not found")
    item = _session_items(db, m, [adv])[0]
    recaps = _chronicle_items(db, list(db.scalars(
        _chronicle_query(m).where(JournalEntry.id.in_(item.recap_ids)).order_by(ENTRY_AT)
    ))) if item.recap_ids else []
    reward_chars = [p.character_id for p in item.party]
    if not m.is_dm:
        reward_chars = list(db.scalars(select(Character.id).where(
            Character.id.in_(reward_chars), Character.owner_id == user.id
        )))
    hexes: list[HexItem] = []
    if adv.starts_at and adv.completed_at:
        # Reveals made by anyone from the start of play until a few hours after it was closed.
        window = (adv.starts_at - timedelta(hours=1), adv.completed_at + timedelta(hours=12))
        rows = db.execute(_hex_query(m).where(HexCell.revealed_at.between(*window)).order_by(HexCell.revealed_at)
                          .limit(LIST_LIMIT)).all()
        hexes = [_hex_item(c, name) for c, name in rows]
    start = None
    if adv.start_hex_id:
        row = db.execute(_hex_query(m).where(HexCell.id == adv.start_hex_id)).first()
        start = _hex_item(*row) if row else None
    return SessionSummary(
        **item.model_dump(), recaps=recaps, rewards=_rewards(db, reward_chars, None, None, adventure_id=adv.id),
        hexes_revealed=hexes, start_hex=start, world=visible_outcomes(db, m, adv.id),
    )


@router.get("/campaigns/{campaign_id}/timeline", response_model=Timeline)
def timeline(campaign_id: uuid.UUID, user: CurrentUser, db: DB, before: date | None = None, days: int = 20) -> Timeline:
    """Sessions and shared chronicle entries grouped by day (in the campaign's time zone), newest first."""
    m = get_membership(db, campaign_id, user)
    days = min(max(days, 1), 60)
    tz = ZoneInfo(m.campaign.timezone or "UTC")
    cutoff = datetime.combine(before, datetime.min.time(), tz) if before else None

    adv_q = _visible_adventures(m).where(Adventure.status == AdventureStatus.completed.value)
    adv_at = func.coalesce(Adventure.starts_at, Adventure.completed_at)
    if cutoff:
        adv_q = adv_q.where(adv_at < cutoff)
    fetched = list(db.scalars(adv_q.order_by(adv_at.desc()).limit(days * 5)))
    advs = _seen(db, m, fetched)

    entry_q = _chronicle_query(m)
    if before:
        entry_q = entry_q.where(or_(
            JournalEntry.session_date < before,
            and_(JournalEntry.session_date.is_(None), JournalEntry.created_at < cutoff),
        ))
    entry_day = func.coalesce(JournalEntry.session_date, func.date(JournalEntry.created_at))
    entries = list(db.scalars(entry_q.order_by(entry_day.desc(), JournalEntry.created_at.desc()).limit(days * 10)))

    def adv_day(a: Adventure) -> date:
        return (a.starts_at or a.completed_at).astimezone(tz).date()

    def entry_date(e: JournalEntry) -> date:
        return e.session_date or e.created_at.astimezone(tz).date()

    grouped: dict[date, TimelineDay] = {}
    for s, a in zip(_session_items(db, m, advs), advs, strict=True):
        grouped.setdefault(adv_day(a), TimelineDay(day=adv_day(a), sessions=[], chronicle=[])).sessions.append(s)
    for item, e in zip(_chronicle_items(db, entries), entries, strict=True):
        d = entry_date(e)
        grouped.setdefault(d, TimelineDay(day=d, sessions=[], chronicle=[])).chronicle.append(item)
    ordered = sorted(grouped.values(), key=lambda x: x.day, reverse=True)
    # Only days we know are complete: the last fetched day may be cut off by the query limits.
    truncated = len(fetched) == days * 5 or len(entries) == days * 10
    if truncated and len(ordered) > 1:
        ordered = ordered[:-1]
    page = ordered[:days]
    more = len(ordered) > days or truncated
    return Timeline(days=page, next_before=page[-1].day if page and more else None)
