"""Player-to-player trades: one side offers, the other accepts, and both halves move at once."""

import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, Membership, get_membership
from app.core.events import publish
from app.modules.characters.models import Character, CharacterStatus
from app.modules.discord.outbox import post as discord_post
from app.modules.economy.models import EconomyTxn, Item, Trade, TradeLine, TradeStatus, TxnKind
from app.modules.economy.router import cur_map, currency_for, done, items_out, load_item, summary
from app.modules.economy.schemas import Bundle, BundleOut, HoldingOut, TradeIn, TradeOut
from app.modules.economy.service import Writer, lock_characters
from app.modules.ledger.service import currencies
from app.modules.notifications.service import notify
from app.modules.users.models import User

router = APIRouter(tags=["trades"])

OPEN_TRADES_PER_CHARACTER = 20


def _owns(c: Character, m: Membership) -> bool:
    # A DM answers for characters nobody plays (placeholders).
    return c.owner_id == m.user.id or (c.owner_id is None and m.is_dm)


def trades_out(db: Session, trades: list[Trade], m: Membership) -> list[TradeOut]:
    if not trades:
        return []
    lines = list(db.scalars(select(TradeLine).where(TradeLine.trade_id.in_([t.id for t in trades]))))
    items = {i.id: i for i in items_out(db, list(db.scalars(
        select(Item).where(Item.id.in_({ln.item_id for ln in lines if ln.item_id})))))}
    keys = {c.id: c.key for c in currencies(db, trades[0].campaign_id)}
    chars = {c.id: c for c in db.scalars(select(Character).where(Character.id.in_(
        {t.from_character_id for t in trades} | {t.to_character_id for t in trades})))}
    owners = {u.id: u.display_name for u in db.scalars(select(User).where(
        User.id.in_({c.owner_id for c in chars.values() if c.owner_id})))}
    reversed_ = set(db.scalars(select(EconomyTxn.id).where(
        EconomyTxn.id.in_({t.txn_id for t in trades if t.txn_id}), EconomyTxn.reversed_at.is_not(None))))

    def bundle(t: Trade, side: str) -> BundleOut:
        mine = [ln for ln in lines if ln.trade_id == t.id and ln.side == side]
        return BundleOut(
            items=[HoldingOut(item=items[ln.item_id], quantity=ln.quantity) for ln in mine
                   if ln.item_id in items],
            currencies={keys[ln.currency_id]: ln.quantity for ln in mine if ln.currency_id in keys})

    out = []
    for t in trades:
        src, dst = chars[t.from_character_id], chars[t.to_character_id]
        pending = t.status == TradeStatus.pending.value
        out.append(TradeOut(
            id=t.id, created_at=t.created_at, status=t.status, message=t.message,
            from_character_id=src.id, from_character_name=src.name, from_owner_name=owners.get(src.owner_id),
            to_character_id=dst.id, to_character_name=dst.name, to_owner_name=owners.get(dst.owner_id),
            give=bundle(t, "give"), get=bundle(t, "get"), decided_at=t.decided_at, txn_id=t.txn_id,
            reversed=t.txn_id in reversed_, can_accept=pending and _owns(dst, m),
            can_cancel=pending and (_owns(src, m) or t.created_by_id == m.user.id)))
    return out


def _lines(db: Session, campaign_id: uuid.UUID, side: str, b: Bundle) -> list[TradeLine]:
    curs = cur_map(db, campaign_id)
    out = [TradeLine(side=side, item_id=load_item(db, i.item_id, campaign_id).id, quantity=i.quantity) for i in b.items]
    out += [TradeLine(side=side, currency_id=currency_for(curs, k, movable=True).id, quantity=v)
            for k, v in b.currencies.items()]
    return out


@router.post("/characters/{char_id}/trades", response_model=TradeOut, status_code=201)
def offer(char_id: uuid.UUID, body: TradeIn, user: CurrentUser, db: DB) -> TradeOut:
    src = db.get(Character, char_id)
    if src is None:
        raise HTTPException(404, "Character not found")
    m = get_membership(db, src.campaign_id, user)
    if not _owns(src, m):
        raise HTTPException(404, "Character not found")
    dst = db.get(Character, body.to_character_id)
    if dst is None or dst.campaign_id != src.campaign_id or dst.id == src.id:
        raise HTTPException(422, "Choose another character in this campaign")
    if src.status != CharacterStatus.active.value or dst.status != CharacterStatus.active.value:
        raise HTTPException(409, "Both characters must be active")
    lines = _lines(db, src.campaign_id, "give", body.give) + _lines(db, src.campaign_id, "get", body.get)
    if not lines:
        raise HTTPException(422, "Offer or ask for something")
    keys = [(ln.side, ln.item_id, ln.currency_id) for ln in lines]
    if len(keys) != len(set(keys)):
        raise HTTPException(422, "List each item or currency once per side")
    open_count = len(list(db.scalars(select(Trade.id).where(
        Trade.from_character_id == src.id, Trade.status == TradeStatus.pending.value))))
    if open_count >= OPEN_TRADES_PER_CHARACTER:
        raise HTTPException(409, "Too many open offers. Cancel some first.")
    t = Trade(campaign_id=src.campaign_id, from_character_id=src.id, to_character_id=dst.id,
              message=body.message, created_by_id=user.id)
    db.add(t)
    db.flush()
    for ln in lines:
        ln.trade_id = t.id
    db.add_all(lines)
    db.flush()
    notify(db, dst.owner_id, src.campaign_id, "trade.offer", f"{src.name} offers {dst.name} a trade.",
           f"/c/{src.campaign_id}/market?tab=trades")
    audit(db, "trade.offer", actor_id=user.id, campaign_id=src.campaign_id, target_type="trade", target_id=t.id,
          to=str(dst.id))
    _finish(db, src.campaign_id)
    return trades_out(db, [t], m)[0]


def _finish(db: Session, campaign_id: uuid.UUID) -> None:
    done(db, campaign_id)
    publish(campaign_id, "trades.updated")


@router.get("/campaigns/{campaign_id}/trades", response_model=list[TradeOut])
def list_trades(campaign_id: uuid.UUID, user: CurrentUser, db: DB, status: str | None = None,
                limit: int = 100) -> list[TradeOut]:
    """Trades involving your characters. DMs see every trade."""
    m = get_membership(db, campaign_id, user)
    q = select(Trade).where(Trade.campaign_id == campaign_id)
    if not m.is_dm:
        mine = select(Character.id).where(Character.campaign_id == campaign_id, Character.owner_id == user.id)
        q = q.where(or_(Trade.from_character_id.in_(mine), Trade.to_character_id.in_(mine)))
    if status:
        q = q.where(Trade.status == status)
    trades = list(db.scalars(q.order_by(Trade.created_at.desc()).limit(min(max(limit, 1), 500))))
    return trades_out(db, trades, m)


def _load(db: Session, trade_id: uuid.UUID, user: User) -> tuple[Trade, Membership]:
    # Lock: an accept, a decline and a cancel arriving together must not all succeed.
    t = db.scalar(select(Trade).where(Trade.id == trade_id).with_for_update())
    if t is None:
        raise HTTPException(404, "Trade not found")
    m = get_membership(db, t.campaign_id, user)
    involved = {c.owner_id for c in db.scalars(select(Character).where(
        Character.id.in_([t.from_character_id, t.to_character_id])))}
    if not (m.is_dm or user.id in involved):
        raise HTTPException(404, "Trade not found")
    if t.status != TradeStatus.pending.value:
        raise HTTPException(409, f"This trade was already {t.status}")
    return t, m


@router.post("/trades/{trade_id}/accept", response_model=TradeOut)
def accept(trade_id: uuid.UUID, user: CurrentUser, db: DB) -> TradeOut:
    t, m = _load(db, trade_id, user)
    chars = lock_characters(db, [t.from_character_id, t.to_character_id])
    src, dst = chars[t.from_character_id], chars[t.to_character_id]
    if not _owns(dst, m):
        raise HTTPException(403, f"Only {dst.name}'s player can accept")
    if src.status != CharacterStatus.active.value or dst.status != CharacterStatus.active.value:
        raise HTTPException(409, "Both characters must be active")
    lines = list(db.scalars(select(TradeLine).where(TradeLine.trade_id == t.id)))
    curs = cur_map(db, t.campaign_id)
    keys = {c.id: c.key for c in curs.values()}
    names = {i.id: i.name for i in db.scalars(select(Item).where(Item.id.in_({ln.item_id for ln in lines})))}

    def text(side: str) -> str:
        mine = [ln for ln in lines if ln.side == side]
        return summary([(names[ln.item_id], ln.quantity) for ln in mine if ln.item_id],
                       {keys[ln.currency_id]: ln.quantity for ln in mine if ln.currency_id})

    gave, got = text("give"), text("get")
    txn = EconomyTxn(campaign_id=t.campaign_id, kind=TxnKind.trade.value, character_id=src.id, author_id=user.id,
                     summary=f"Trade: {src.name} gave {gave}; {dst.name} gave {got}")
    w = Writer(db, txn, curs)
    for ln in lines:
        giver, taker = (src, dst) if ln.side == "give" else (dst, src)
        if ln.item_id:
            w.item(giver.id, ln.item_id, -ln.quantity, f"Traded to {taker.name}")
            w.item(taker.id, ln.item_id, ln.quantity, f"Traded from {giver.name}")
        else:
            w.coins(giver.id, ln.currency_id, -ln.quantity, f"Traded to {taker.name}")
            w.coins(taker.id, ln.currency_id, ln.quantity, f"Traded from {giver.name}")
    w.commit_checks(chars)  # 409 if either side no longer has what it promised
    t.status, t.decided_by_id, t.decided_at, t.txn_id = TradeStatus.accepted.value, user.id, utcnow(), txn.id
    notify(db, src.owner_id, t.campaign_id, "trade.accepted", f"{dst.name} accepted {src.name}'s trade.",
           f"/c/{t.campaign_id}/characters/{src.id}")
    discord_post(db, t.campaign_id, "market_channel_id",
                 f"🤝 **{src.name}** and **{dst.name}** traded: {gave} for {got}")
    audit(db, "trade.accept", actor_id=user.id, campaign_id=t.campaign_id, target_type="trade", target_id=t.id,
          txn=str(txn.id))
    _finish(db, t.campaign_id)
    return trades_out(db, [t], m)[0]


def _close(db: Session, trade_id: uuid.UUID, user: User, status: TradeStatus) -> TradeOut:
    t, m = _load(db, trade_id, user)
    src, dst = db.get(Character, t.from_character_id), db.get(Character, t.to_character_id)
    if status is TradeStatus.declined and not (_owns(dst, m) or m.is_dm):
        raise HTTPException(403, f"Only {dst.name}'s player can decline")
    if status is TradeStatus.cancelled and not (_owns(src, m) or t.created_by_id == user.id or m.is_dm):
        raise HTTPException(403, "Only the one who offered it can cancel")
    t.status, t.decided_by_id, t.decided_at = status.value, user.id, utcnow()
    other = src if status is TradeStatus.declined else dst
    notify(db, other.owner_id, t.campaign_id, f"trade.{status.value}",
           f"The trade between {src.name} and {dst.name} was {status.value}.", f"/c/{t.campaign_id}/market?tab=trades")
    audit(db, f"trade.{status.value}", actor_id=user.id, campaign_id=t.campaign_id, target_type="trade",
          target_id=t.id)
    _finish(db, t.campaign_id)
    return trades_out(db, [t], m)[0]


@router.post("/trades/{trade_id}/decline", response_model=TradeOut)
def decline(trade_id: uuid.UUID, user: CurrentUser, db: DB) -> TradeOut:
    return _close(db, trade_id, user, TradeStatus.declined)


@router.post("/trades/{trade_id}/cancel", response_model=TradeOut)
def cancel(trade_id: uuid.UUID, user: CurrentUser, db: DB) -> TradeOut:
    return _close(db, trade_id, user, TradeStatus.cancelled)
