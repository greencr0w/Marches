import uuid
from collections import defaultdict
from datetime import timedelta

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import lock_key, utcnow
from app.core.deps import DB, CurrentUser, Membership, get_membership, require
from app.core.events import publish
from app.modules.adventures.models import Adventure, AdventureStatus, Signup, SignupStatus
from app.modules.campaigns.models import Role
from app.modules.characters.models import Character, CharacterStatus
from app.modules.characters.progress import level_from_balance
from app.modules.discord.outbox import post as discord_post
from app.modules.discord.service import mention as discord_mention
from app.modules.discord.service import url as discord_url
from app.modules.economy.models import EconomyTxn
from app.modules.ledger.models import LEVELS, XP, Currency, EntryKind, LedgerEntry
from app.modules.ledger.schemas import (
    AdjustIn,
    BalanceRow,
    CorrectIn,
    CurrencyIn,
    CurrencyOut,
    CurrencyPatch,
    EntryOut,
    LedgerOut,
    RewardsIn,
    TransferIn,
)
from app.modules.ledger.service import apply_reset, balances, currencies
from app.modules.notifications.service import flush_events, notify
from app.modules.users.models import User

router = APIRouter(tags=["ledger"])


def _cur_map(db: Session, campaign_id: uuid.UUID) -> dict[str, Currency]:
    return {c.key: c for c in currencies(db, campaign_id)}


def _entries_out(db: Session, entries: list[LedgerEntry]) -> list[EntryOut]:
    if not entries:
        return []
    chars = {c.id: c.name for c in db.scalars(select(Character).where(Character.id.in_({e.character_id for e in entries})))}
    curs = {c.id: c.key for c in db.scalars(select(Currency).where(Currency.id.in_({e.currency_id for e in entries})))}
    users = {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_({e.author_id for e in entries if e.author_id})))}
    advs = {a.id: a.title for a in db.scalars(select(Adventure).where(Adventure.id.in_({e.adventure_id for e in entries if e.adventure_id})))}
    corrected = set(db.scalars(select(LedgerEntry.corrects_id).where(LedgerEntry.corrects_id.in_([e.id for e in entries]))))
    groups = {e.transfer_group for e in entries if e.transfer_group}
    economy = set(db.scalars(select(EconomyTxn.id).where(EconomyTxn.id.in_(groups)))) if groups else set()
    return [
        EntryOut(
            id=e.id, created_at=e.created_at, character_id=e.character_id, character_name=chars.get(e.character_id, "?"),
            currency=curs.get(e.currency_id, "?"), amount=e.amount, kind=e.kind, reason=e.reason,
            author_name=users.get(e.author_id) if e.author_id else None, adventure_id=e.adventure_id,
            adventure_title=advs.get(e.adventure_id) if e.adventure_id else None, corrects_id=e.corrects_id,
            corrected=e.id in corrected, economy=e.transfer_group in economy,
        )
        for e in entries
    ]


def _load_char(db: Session, char_id: uuid.UUID, user: User) -> tuple[Character, Membership]:
    c = db.get(Character, char_id)
    if c is None:
        raise HTTPException(404, "Character not found")
    m = get_membership(db, c.campaign_id, user)
    if not (m.is_dm or c.owner_id == user.id):
        raise HTTPException(404, "Character not found")  # balances are private to the player and DMs
    return c, m


def _summary(amounts: dict[str, int], curs: dict[str, Currency]) -> str:
    return ", ".join(f"{v:+,} {k if k != XP else 'XP'}" for k, v in amounts.items() if v and k in curs)


DOUBLE_SUBMIT = timedelta(seconds=15)


def _just_written(db: Session, **match: object) -> bool:
    """True when an identical entry was written moments ago: almost always a double click or a retry."""
    stmt = select(LedgerEntry.id).where(LedgerEntry.created_at > utcnow() - DOUBLE_SUBMIT)
    for k, v in match.items():
        stmt = stmt.where(getattr(LedgerEntry, k) == v)
    return db.scalar(stmt.limit(1)) is not None


def _done(db: Session, campaign_id: uuid.UUID) -> None:
    db.commit()
    flush_events(db)
    publish(campaign_id, "characters.updated")


# ---- currencies -------------------------------------------------------------


@router.get("/campaigns/{campaign_id}/currencies", response_model=list[CurrencyOut])
def list_currencies(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> list[Currency]:
    get_membership(db, campaign_id, user)
    return currencies(db, campaign_id)


@router.post("/campaigns/{campaign_id}/currencies", response_model=CurrencyOut, status_code=201)
def create_currency(campaign_id: uuid.UUID, body: CurrencyIn, user: CurrentUser, db: DB) -> Currency:
    require(get_membership(db, campaign_id, user), Role.admin)
    lock_key(db, "currency-key", campaign_id, body.key)
    if body.key in _cur_map(db, campaign_id):
        raise HTTPException(409, "A currency with that key already exists")
    cur = Currency(campaign_id=campaign_id, **body.model_dump())
    db.add(cur)
    db.flush()
    audit(db, "currency.create", actor_id=user.id, campaign_id=campaign_id, target_type="currency",
          target_id=cur.id, key=cur.key)
    db.commit()
    return cur


@router.patch("/currencies/{cur_id}", response_model=CurrencyOut)
def update_currency(cur_id: uuid.UUID, body: CurrencyPatch, user: CurrentUser, db: DB) -> Currency:
    cur = db.get(Currency, cur_id)
    if cur is None:
        raise HTTPException(404, "Currency not found")
    require(get_membership(db, cur.campaign_id, user), Role.admin)
    changes = body.model_dump(exclude_unset=True)
    if cur.key in (XP, LEVELS) and ({"transferable", "reset_period"} & changes.keys()):
        raise HTTPException(409, "XP and levels can't be transferred or reset")
    for k, v in changes.items():
        setattr(cur, k, v)
    audit(db, "currency.update", actor_id=user.id, campaign_id=cur.campaign_id, target_type="currency",
          target_id=cur.id, **changes)
    db.commit()
    return cur


@router.delete("/currencies/{cur_id}", status_code=204)
def delete_currency(cur_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    cur = db.get(Currency, cur_id)
    if cur is None:
        raise HTTPException(404, "Currency not found")
    require(get_membership(db, cur.campaign_id, user), Role.admin)
    if cur.system:
        raise HTTPException(409, "XP, gold and milestone levels can't be removed")
    if db.scalar(select(LedgerEntry.id).where(LedgerEntry.currency_id == cur.id).limit(1)):
        raise HTTPException(409, "This currency has history and can't be removed")
    db.delete(cur)
    audit(db, "currency.delete", actor_id=user.id, campaign_id=cur.campaign_id, target_type="currency",
          target_id=cur.id, key=cur.key)
    db.commit()


@router.post("/currencies/{cur_id}/reset", status_code=200)
def reset_currency_now(cur_id: uuid.UUID, user: CurrentUser, db: DB) -> dict:
    cur = db.get(Currency, cur_id)
    if cur is None:
        raise HTTPException(404, "Currency not found")
    require(get_membership(db, cur.campaign_id, user), Role.admin)
    if cur.key == XP or cur.reset_period == "none":
        raise HTTPException(409, "Only currencies with a weekly or monthly reset can be reset")
    n = apply_reset(db, cur, user.id)
    audit(db, "currency.reset", actor_id=user.id, campaign_id=cur.campaign_id, target_type="currency",
          target_id=cur.id, entries=n)
    _done(db, cur.campaign_id)
    return {"entries": n}


# ---- balances and history ---------------------------------------------------


@router.get("/characters/{char_id}/ledger", response_model=LedgerOut)
def character_ledger(char_id: uuid.UUID, user: CurrentUser, db: DB, limit: int = 200) -> LedgerOut:
    c, _ = _load_char(db, char_id, user)
    entries = list(db.scalars(
        select(LedgerEntry).where(LedgerEntry.character_id == c.id)
        .order_by(LedgerEntry.created_at.desc()).limit(min(max(limit, 1), 1000))
    ))
    return LedgerOut(balances=balances(db, [c])[c.id], entries=_entries_out(db, entries))


@router.get("/campaigns/{campaign_id}/balances", response_model=list[BalanceRow])
def campaign_balances(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> list[BalanceRow]:
    m = get_membership(db, campaign_id, user)
    require(m, Role.dm)
    chars = list(db.scalars(select(Character).where(
        Character.campaign_id == campaign_id, Character.status == CharacterStatus.active.value
    ).order_by(Character.name)))
    bal = balances(db, chars)
    owners = {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_({c.owner_id for c in chars if c.owner_id})))}
    return [BalanceRow(character_id=c.id, character_name=c.name, owner_name=owners.get(c.owner_id),
                       level=level_from_balance(m.campaign, c, bal[c.id]), balances=bal[c.id]) for c in chars]


# ---- writing ----------------------------------------------------------------


@router.get("/adventures/{adv_id}/rewards", response_model=list[EntryOut])
def adventure_rewards(adv_id: uuid.UUID, user: CurrentUser, db: DB) -> list[EntryOut]:
    adv = db.get(Adventure, adv_id)
    if adv is None:
        raise HTTPException(404, "Adventure not found")
    require(get_membership(db, adv.campaign_id, user), Role.dm)
    return _entries_out(db, list(db.scalars(
        select(LedgerEntry).where(LedgerEntry.adventure_id == adv.id).order_by(LedgerEntry.created_at)
    )))


@router.post("/adventures/{adv_id}/rewards", response_model=list[EntryOut], status_code=201)
def distribute_rewards(adv_id: uuid.UUID, body: RewardsIn, user: CurrentUser, db: DB) -> list[EntryOut]:
    """Give XP and currency to the characters who attended. Can be run more than once (e.g. a bonus)."""
    adv = db.get(Adventure, adv_id)
    if adv is None:
        raise HTTPException(404, "Adventure not found")
    m = get_membership(db, adv.campaign_id, user)
    if not (m.is_admin or (m.is_dm and adv.dm_id == user.id)):
        raise HTTPException(403, "Only this adventure's DM or a campaign admin can hand out rewards")
    if adv.status != AdventureStatus.completed.value:
        raise HTTPException(409, "Complete the adventure first")
    attended = {s.character_id: s.user_id for s in db.scalars(
        select(Signup).where(Signup.adventure_id == adv.id, Signup.status == SignupStatus.attended.value)
    )}
    extra = set(body.per_character) - set(attended)
    if extra:
        raise HTTPException(422, "Rewards can only go to characters who attended")
    curs = _cur_map(db, adv.campaign_id)
    unknown = ({*body.everyone} | {k for a in body.per_character.values() for k in a}) - set(curs)
    if unknown:
        raise HTTPException(422, f"Unknown currency: {', '.join(sorted(unknown))}")
    db.refresh(adv, with_for_update=True)  # one hand-out at a time per adventure
    if _just_written(db, adventure_id=adv.id, kind=EntryKind.reward.value, author_id=user.id):
        raise HTTPException(409, "Rewards for this adventure were handed out a moment ago. "
                                 "Check the list before giving a second round.")
    reason = body.reason or f"Rewards: {adv.title}"
    written: list[LedgerEntry] = []
    for char_id, owner in attended.items():
        totals: dict[str, int] = defaultdict(int)
        for k, v in body.everyone.items():
            totals[k] += v
        for k, v in body.per_character.get(char_id, {}).items():
            totals[k] += v
        for k, v in totals.items():
            if v:
                e = LedgerEntry(campaign_id=adv.campaign_id, character_id=char_id, currency_id=curs[k].id, amount=v,
                                kind=EntryKind.reward.value, reason=reason, author_id=user.id, adventure_id=adv.id)
                db.add(e)
                written.append(e)
        if any(totals.values()):
            notify(db, owner, adv.campaign_id, "rewards", f"Rewards from “{adv.title}”: {_summary(totals, curs)}.",
                   f"/c/{adv.campaign_id}/characters/{char_id}", adventure_id=adv.id)
    if not written:
        raise HTTPException(422, "Nothing to hand out")
    db.flush()
    _post_rewards(db, adv, written, curs)
    audit(db, "rewards.distribute", actor_id=user.id, campaign_id=adv.campaign_id, target_type="adventure",
          target_id=adv.id, entries=len(written))
    _done(db, adv.campaign_id)
    return _entries_out(db, written)


def _post_rewards(db: Session, adv: Adventure, written: list[LedgerEntry], curs: dict[str, Currency]) -> None:
    by_id = {c.id: c for c in curs.values()}
    per: dict[uuid.UUID, dict[str, int]] = defaultdict(dict)
    for e in written:
        per[e.character_id][by_id[e.currency_id].key] = e.amount
    chars = {c.id: c for c in db.scalars(select(Character).where(Character.id.in_(per)))}
    owners = {u.id: u for u in db.scalars(select(User).where(User.id.in_({c.owner_id for c in chars.values() if c.owner_id})))}
    lines = [f"🏆 **Rewards for “{adv.title}”**"]
    for cid, amounts in per.items():
        ch = chars[cid]
        mention = discord_mention(owners.get(ch.owner_id)) if ch.owner_id else ""
        lines.append(f"• {ch.name}{f' ({mention})' if mention else ''}: {_summary(amounts, curs)}")
    lines.append(discord_url(f"/c/{adv.campaign_id}/adventures/{adv.id}"))
    discord_post(db, adv.campaign_id, "rewards_channel_id", "\n".join(lines))


@router.post("/characters/{char_id}/ledger", response_model=EntryOut, status_code=201)
def adjust(char_id: uuid.UUID, body: AdjustIn, user: CurrentUser, db: DB) -> EntryOut:
    c, m = _load_char(db, char_id, user)
    require(m, Role.dm)
    cur = _cur_map(db, c.campaign_id).get(body.currency)
    if cur is None:
        raise HTTPException(422, "Unknown currency")
    if body.amount == 0:
        raise HTTPException(422, "Amount can't be zero")
    db.refresh(c, with_for_update=True)
    if _just_written(db, character_id=c.id, currency_id=cur.id, amount=body.amount, kind=EntryKind.manual.value,
                     author_id=user.id):
        raise HTTPException(409, "That exact change was just made. Check the history before repeating it.")
    e = LedgerEntry(campaign_id=c.campaign_id, character_id=c.id, currency_id=cur.id, amount=body.amount,
                    kind=EntryKind.manual.value, reason=body.reason, author_id=user.id)
    db.add(e)
    db.flush()
    notify(db, c.owner_id, c.campaign_id, "ledger.adjust",
           f"{c.name}: {_summary({cur.key: body.amount}, {cur.key: cur})} ({body.reason}).",
           f"/c/{c.campaign_id}/characters/{c.id}")
    audit(db, "ledger.adjust", actor_id=user.id, campaign_id=c.campaign_id, target_type="character",
          target_id=c.id, currency=cur.key, amount=body.amount, reason=body.reason)
    _done(db, c.campaign_id)
    return _entries_out(db, [e])[0]


@router.post("/ledger/{entry_id}/correct", response_model=list[EntryOut], status_code=201)
def correct(entry_id: uuid.UUID, body: CorrectIn, user: CurrentUser, db: DB) -> list[EntryOut]:
    """Fix a mistake without rewriting history: a reversing entry, plus the right amount if non-zero."""
    # Lock the entry so two quick clicks can't both pass the "already corrected" check.
    orig = db.scalar(select(LedgerEntry).where(LedgerEntry.id == entry_id).with_for_update())
    if orig is None:
        raise HTTPException(404, "Entry not found")
    require(get_membership(db, orig.campaign_id, user), Role.dm)
    if orig.kind == EntryKind.transfer.value:
        raise HTTPException(409, "Transfers can't be corrected; make a new transfer back")
    if orig.kind == EntryKind.correction.value:
        raise HTTPException(409, "Correct the original entry instead")
    if orig.transfer_group and db.get(EconomyTxn, orig.transfer_group):
        raise HTTPException(409, "This came from an item hand-out, purchase or trade. Reverse it from the "
                                 "character's inventory so the items and coins stay together.")
    if db.scalar(select(LedgerEntry.id).where(LedgerEntry.corrects_id == orig.id).limit(1)):
        raise HTTPException(409, "This entry has already been corrected")
    out = [LedgerEntry(campaign_id=orig.campaign_id, character_id=orig.character_id, currency_id=orig.currency_id,
                       amount=-orig.amount, kind=EntryKind.correction.value,
                       reason=f"Correction: {body.reason}", author_id=user.id, adventure_id=orig.adventure_id,
                       corrects_id=orig.id)]
    if body.new_amount:
        out.append(LedgerEntry(campaign_id=orig.campaign_id, character_id=orig.character_id,
                               currency_id=orig.currency_id, amount=body.new_amount, kind=EntryKind.correction.value,
                               reason=f"Corrected amount: {body.reason}", author_id=user.id,
                               adventure_id=orig.adventure_id, corrects_id=orig.id))
    db.add_all(out)
    db.flush()
    ch = db.get(Character, orig.character_id)
    cur = db.get(Currency, orig.currency_id)
    if ch is not None and cur is not None:
        notify(db, ch.owner_id, orig.campaign_id, "ledger.correct",
               f"{ch.name}: an entry of {orig.amount:+,} {cur.key} was corrected to {body.new_amount:+,} "
               f"({body.reason}).", f"/c/{orig.campaign_id}/characters/{ch.id}")
    audit(db, "ledger.correct", actor_id=user.id, campaign_id=orig.campaign_id, target_type="ledger",
          target_id=orig.id, old=orig.amount, new=body.new_amount, reason=body.reason)
    _done(db, orig.campaign_id)
    return _entries_out(db, out)


@router.post("/characters/{char_id}/transfer", response_model=list[EntryOut], status_code=201)
def transfer(char_id: uuid.UUID, body: TransferIn, user: CurrentUser, db: DB) -> list[EntryOut]:
    # Lock the sender so two simultaneous transfers can't both spend the same coins.
    src = db.scalar(select(Character).where(Character.id == char_id).with_for_update())
    if src is None:
        raise HTTPException(404, "Character not found")
    m = get_membership(db, src.campaign_id, user)
    if src.owner_id != user.id and not m.is_dm:
        raise HTTPException(404, "Character not found")
    dst = db.get(Character, body.to_character_id)
    if dst is None or dst.campaign_id != src.campaign_id or dst.id == src.id:
        raise HTTPException(422, "Choose another character in this campaign")
    if src.status != CharacterStatus.active.value or dst.status != CharacterStatus.active.value:
        raise HTTPException(409, "Both characters must be active")
    cur = _cur_map(db, src.campaign_id).get(body.currency)
    if cur is None or not cur.transferable or cur.key == XP:
        raise HTTPException(422, "That can't be transferred")
    if _just_written(db, character_id=src.id, currency_id=cur.id, amount=-body.amount,
                     kind=EntryKind.transfer.value, author_id=user.id):
        raise HTTPException(409, "That transfer was just made. Check the history before repeating it.")
    if balances(db, [src])[src.id].get(cur.key, 0) < body.amount:
        raise HTTPException(409, f"{src.name} doesn't have {body.amount} {cur.key}")
    group = uuid.uuid4()
    note = f" ({body.note})" if body.note else ""
    out = [
        LedgerEntry(campaign_id=src.campaign_id, character_id=src.id, currency_id=cur.id, amount=-body.amount,
                    kind=EntryKind.transfer.value, reason=f"To {dst.name}{note}", author_id=user.id,
                    transfer_group=group),
        LedgerEntry(campaign_id=src.campaign_id, character_id=dst.id, currency_id=cur.id, amount=body.amount,
                    kind=EntryKind.transfer.value, reason=f"From {src.name}{note}", author_id=user.id,
                    transfer_group=group),
    ]
    db.add_all(out)
    db.flush()
    notify(db, dst.owner_id, src.campaign_id, "ledger.transfer",
           f"{src.name} sent {dst.name} {body.amount:,} {cur.key}.", f"/c/{src.campaign_id}/characters/{dst.id}")
    audit(db, "ledger.transfer", actor_id=user.id, campaign_id=src.campaign_id, target_type="character",
          target_id=src.id, to=dst.id, currency=cur.key, amount=body.amount)
    _done(db, src.campaign_id)
    return _entries_out(db, out)
