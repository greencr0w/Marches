"""Community statistics: how the campaign is going, from data everyone may already see.

Counts only what players can see (completed sessions, public characters, revealed hexes on shared
maps, published wiki pages, approved chronicle entries). DMs also get totals that include hidden
things, marked as such. Balances stay private: rewards are summed across the whole campaign only.
"""

import re
import uuid
from collections import Counter
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select

from app.core.deps import DB, CurrentUser, get_membership
from app.modules.adventures.models import Adventure, AdventureStatus, Signup, SignupStatus
from app.modules.campaigns.models import CampaignMember, Role
from app.modules.characters.models import PUBLIC_STATUSES, Character, CharacterStatus
from app.modules.characters.progress import levels
from app.modules.journals.models import EntryKind as JournalKind
from app.modules.journals.models import EntryStatus, JournalEntry
from app.modules.ledger.models import Currency, EntryKind, LedgerEntry
from app.modules.maps.models import HexCell, HexMap, Visibility
from app.modules.users.models import User
from app.modules.wiki.models import PageVisibility, WikiPage

router = APIRouter(tags=["stats"])

MONTHS = 12
TOP = 10


class Totals(BaseModel):
    sessions: int
    sessions_last_30_days: int
    upcoming: int
    players: int
    dms: int
    active_characters: int
    retired_characters: int
    fallen_characters: int
    hexes_revealed: int
    hexes_total: int | None  # DMs only
    wiki_pages: int
    chronicle_entries: int
    average_party: float | None


class Bar(BaseModel):
    label: str
    value: int
    id: uuid.UUID | None = None


class RewardTotal(BaseModel):
    key: str
    name: str
    amount: int


class StatsOut(BaseModel):
    totals: Totals
    sessions_by_month: list[Bar]  # oldest first, the last 12 months including this one
    top_dms: list[Bar]  # sessions run
    top_characters: list[Bar]  # sessions played
    top_players: list[Bar]  # sessions played, across their characters
    levels: list[Bar]  # active characters per level
    classes: list[Bar]  # active characters per class (each class of a multiclass counts)
    rewards: list[RewardTotal]  # handed out after sessions, campaign-wide
    first_session: date | None


def _month(d: datetime) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _class_names(char_class: str) -> list[str]:
    out = []
    for part in re.split(r"[/,;&+]", char_class or ""):
        name = re.sub(r"\d+", "", part).strip()
        if name:
            out.append(name.split()[0].capitalize() if len(name.split()) == 1 else name.title())
    return out


@router.get("/campaigns/{campaign_id}/stats", response_model=StatsOut)
def campaign_stats(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> StatsOut:
    m = get_membership(db, campaign_id, user)
    now = datetime.now(UTC)
    done = list(db.scalars(select(Adventure).where(
        Adventure.campaign_id == campaign_id, Adventure.status == AdventureStatus.completed.value,
    )))
    done_ids = [a.id for a in done]
    when = {a.id: (a.starts_at or a.completed_at or a.created_at) for a in done}

    roles = Counter(db.scalars(select(CampaignMember.role).where(CampaignMember.campaign_id == campaign_id)))
    chars = list(db.scalars(select(Character).where(
        Character.campaign_id == campaign_id, Character.status.in_(PUBLIC_STATUSES),
    )))
    status = Counter(c.status for c in chars)
    active = [c for c in chars if c.status == CharacterStatus.active.value]

    attended = db.execute(select(Signup.adventure_id, Signup.character_id, Signup.user_id).where(
        Signup.adventure_id.in_(done_ids), Signup.status == SignupStatus.attended.value,
    )).all() if done_ids else []
    party_sizes = Counter(a for a, _, _ in attended)

    # Sessions per month, last 12 months.
    first = date(now.year, now.month, 1)
    months = []
    y, mo = first.year, first.month
    for _ in range(MONTHS):
        months.append(f"{y:04d}-{mo:02d}")
        y, mo = (y, mo - 1) if mo > 1 else (y - 1, 12)
    months.reverse()
    per_month = Counter(_month(when[a]) for a in done_ids)

    names = {u.id: u.display_name for u in db.scalars(select(User).where(
        User.id.in_({a.dm_id for a in done if a.dm_id} | {u for _, _, u in attended})
    ))} if done_ids else {}
    char_names = {c.id: c.name for c in chars}
    dm_runs = Counter(a.dm_id for a in done if a.dm_id)
    char_runs = Counter(c for _, c, _ in attended if c in char_names)
    player_runs = Counter(u for _, _, u in attended)

    lv = levels(db, m.campaign, active)
    by_level = Counter(lv[c.id] for c in active)
    by_class = Counter(n for c in active for n in _class_names(c.char_class))

    rewards = db.execute(
        select(Currency.key, Currency.name, func.coalesce(func.sum(LedgerEntry.amount), 0))
        .join(LedgerEntry, LedgerEntry.currency_id == Currency.id)
        .where(LedgerEntry.campaign_id == campaign_id, LedgerEntry.kind == EntryKind.reward.value)
        .group_by(Currency.key, Currency.name).order_by(Currency.key)
    ).all()

    shared_maps = select(HexMap.id).where(HexMap.campaign_id == campaign_id)
    if not m.is_dm:
        shared_maps = shared_maps.where(HexMap.visible_to_players.is_(True))
    revealed = db.scalar(select(func.count()).select_from(HexCell).where(
        HexCell.map_id.in_(shared_maps), HexCell.visibility == Visibility.revealed.value,
    )) or 0
    total_hexes = db.scalar(select(func.count()).select_from(HexCell).where(
        HexCell.map_id.in_(select(HexMap.id).where(HexMap.campaign_id == campaign_id)),
    )) if m.is_dm else None

    wiki = db.scalar(select(func.count()).select_from(WikiPage).where(
        WikiPage.campaign_id == campaign_id, WikiPage.visibility == PageVisibility.players.value,
    )) or 0
    chronicle = db.scalar(select(func.count()).select_from(JournalEntry).where(
        JournalEntry.campaign_id == campaign_id, JournalEntry.status == EntryStatus.approved.value,
        JournalEntry.kind != JournalKind.dm_private.value,
    )) or 0
    open_advs = select(func.count()).select_from(Adventure).where(
        Adventure.campaign_id == campaign_id, Adventure.status == AdventureStatus.open.value,
    )
    if not m.is_dm:  # announced = players have been told, so gated ones stay uncounted
        open_advs = open_advs.where(Adventure.announced_at.is_not(None))
    upcoming = db.scalar(open_advs) or 0

    def bars(counter: Counter, label, limit=TOP) -> list[Bar]:
        return [Bar(id=k, label=label(k), value=v) for k, v in counter.most_common(limit)]

    return StatsOut(
        totals=Totals(
            sessions=len(done),
            sessions_last_30_days=sum(1 for a in done_ids if when[a] >= now - timedelta(days=30)),
            upcoming=upcoming,
            players=roles.get(Role.player.value, 0), dms=roles.get(Role.dm.value, 0) + roles.get(Role.admin.value, 0),
            active_characters=len(active), retired_characters=status.get(CharacterStatus.retired.value, 0),
            fallen_characters=status.get(CharacterStatus.deceased.value, 0),
            hexes_revealed=revealed, hexes_total=total_hexes, wiki_pages=wiki, chronicle_entries=chronicle,
            average_party=round(sum(party_sizes.values()) / len(party_sizes), 1) if party_sizes else None,
        ),
        sessions_by_month=[Bar(label=k, value=per_month.get(k, 0)) for k in months],
        top_dms=bars(dm_runs, lambda k: names.get(k, "?")),
        top_characters=bars(char_runs, lambda k: char_names.get(k, "?")),
        top_players=bars(player_runs, lambda k: names.get(k, "?")),
        levels=[Bar(label=str(k), value=v) for k, v in sorted(by_level.items())],
        classes=[Bar(label=k, value=v) for k, v in by_class.most_common(15)],
        rewards=[RewardTotal(key=k, name=n, amount=int(a)) for k, n, a in rewards],
        first_session=min(when.values()).date() if when else None,
    )
