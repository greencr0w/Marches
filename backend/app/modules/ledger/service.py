import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.modules.characters.models import Character, CharacterStatus
from app.modules.ledger.models import GOLD, LEVELS, XP, Currency, EntryKind, LedgerEntry


def ensure_system_currencies(db: Session, campaign_id: uuid.UUID) -> None:
    have = set(db.scalars(select(Currency.key).where(Currency.campaign_id == campaign_id)))
    if XP not in have:
        db.add(Currency(campaign_id=campaign_id, key=XP, name="Experience", system=True, transferable=False,
                        position=0))
    if GOLD not in have:
        db.add(Currency(campaign_id=campaign_id, key=GOLD, name="Gold", system=True, position=1))
    if LEVELS not in have:
        db.add(Currency(campaign_id=campaign_id, key=LEVELS, name="Milestone levels", system=True,
                        transferable=False, position=2))


def currencies(db: Session, campaign_id: uuid.UUID) -> list[Currency]:
    return list(db.scalars(
        select(Currency).where(Currency.campaign_id == campaign_id).order_by(Currency.position, Currency.name)
    ))


def balances(db: Session, chars: list[Character]) -> dict[uuid.UUID, dict[str, int]]:
    """{character_id: {currency_key: balance}} including starting XP and gold."""
    if not chars:
        return {}
    campaign_ids = {c.campaign_id for c in chars}
    keys = {cur.id: cur.key for cur in db.scalars(select(Currency).where(Currency.campaign_id.in_(campaign_ids)))}
    out: dict[uuid.UUID, dict[str, int]] = defaultdict(dict)
    for c in chars:
        out[c.id] = {k: 0 for k in keys.values()}
        out[c.id][XP] = c.starting_xp
        out[c.id][GOLD] = c.starting_gold
    rows = db.execute(
        select(LedgerEntry.character_id, LedgerEntry.currency_id, func.sum(LedgerEntry.amount))
        .where(LedgerEntry.character_id.in_([c.id for c in chars]))
        .group_by(LedgerEntry.character_id, LedgerEntry.currency_id)
    )
    for cid, cur_id, total in rows:
        key = keys.get(cur_id)
        if key:
            out[cid][key] = out[cid].get(key, 0) + int(total)
    return dict(out)


def _period_start(now: datetime, period: str, tz: str) -> datetime:
    """Start of the current week (Monday 00:00) or month, in the campaign's time zone."""
    local = now.astimezone(ZoneInfo(tz)).replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "weekly":
        return local - timedelta(days=local.weekday())
    return local.replace(day=1)


def apply_reset(
    db: Session, cur: Currency, author_id: uuid.UUID | None, now: datetime | None = None, *, only_if_due: bool = False
) -> int:
    """Set every active character's balance of `cur` to cur.reset_to. Returns entries written.
    only_if_due (the scheduled job): skip when someone reset it this period while we waited for the lock."""
    from app.modules.campaigns.models import Campaign

    now = now or utcnow()
    # Lock the currency: a manual reset and the scheduled one at the same moment would both write entries.
    db.refresh(cur, with_for_update=True)
    if only_if_due and cur.last_reset_at is not None:
        tz = db.scalar(select(Campaign.timezone).where(Campaign.id == cur.campaign_id)) or "UTC"
        if cur.reset_period in ("weekly", "monthly") and cur.last_reset_at >= _period_start(now, cur.reset_period, tz):
            return 0
    chars = list(db.scalars(select(Character).where(
        Character.campaign_id == cur.campaign_id, Character.status == CharacterStatus.active.value
    )))
    bal = balances(db, chars)
    n = 0
    for c in chars:
        diff = cur.reset_to - bal[c.id].get(cur.key, 0)
        if diff:
            db.add(LedgerEntry(campaign_id=cur.campaign_id, character_id=c.id, currency_id=cur.id, amount=diff,
                               kind=EntryKind.reset.value, reason=f"{cur.name} reset to {cur.reset_to}",
                               author_id=author_id, created_at=now))
            n += 1
    cur.last_reset_at = now
    return n


def due_resets(db: Session, now: datetime | None = None) -> list[Currency]:
    from app.modules.campaigns.models import Campaign

    now = now or utcnow()
    out = []
    for cur, tz in db.execute(
        select(Currency, Campaign.timezone).join(Campaign, Campaign.id == Currency.campaign_id)
        .where(Currency.reset_period.in_(("weekly", "monthly")))
    ):
        if cur.last_reset_at is None or cur.last_reset_at < _period_start(now, cur.reset_period, tz):
            out.append(cur)
    return out
