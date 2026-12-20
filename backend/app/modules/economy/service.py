"""The rules every economy write goes through: lock, check, write entries, never go below zero."""

import uuid
from collections import defaultdict
from collections.abc import Iterable

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.modules.characters.models import Character
from app.modules.economy.models import EconomyTxn, InventoryEntry, Item, ShopStock, TxnKind
from app.modules.ledger.models import Currency, EntryKind, LedgerEntry
from app.modules.ledger.service import balances

# Ledger kind written for each economy transaction kind.
LEDGER_KIND = {
    TxnKind.grant: EntryKind.manual,
    TxnKind.loot: EntryKind.loot,
    TxnKind.remove: EntryKind.manual,
    TxnKind.use: EntryKind.manual,
    TxnKind.purchase: EntryKind.purchase,
    TxnKind.sale: EntryKind.sale,
    TxnKind.trade: EntryKind.trade,
    TxnKind.reversal: EntryKind.correction,
    TxnKind.downtime: EntryKind.downtime,
}


def lock_characters(db: Session, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, Character]:
    """Lock characters in id order, so two writers touching the same pair can't deadlock.

    Every write that can spend coins or items (transfers, purchases, trades, reversals) takes this
    lock first, which is what stops two requests from spending the same thing twice.
    """
    ids = sorted(set(ids))
    rows = list(db.scalars(select(Character).where(Character.id.in_(ids)).order_by(Character.id).with_for_update()))
    for c in rows:
        db.refresh(c)  # a row loaded earlier in this session may be stale
    return {c.id: c for c in rows}


def holdings(db: Session, char_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, dict[uuid.UUID, int]]:
    """{character_id: {item_id: quantity}} with zero lines left out."""
    out: dict[uuid.UUID, dict[uuid.UUID, int]] = defaultdict(dict)
    ids = list(set(char_ids))
    if not ids:
        return {}
    rows = db.execute(
        select(InventoryEntry.character_id, InventoryEntry.item_id, func.sum(InventoryEntry.quantity))
        .where(InventoryEntry.character_id.in_(ids))
        .group_by(InventoryEntry.character_id, InventoryEntry.item_id)
    )
    for cid, item_id, qty in rows:
        if int(qty):
            out[cid][item_id] = int(qty)
    return {cid: dict(out.get(cid, {})) for cid in ids}


def existing_txn(db: Session, campaign_id: uuid.UUID, request_id: uuid.UUID | None) -> EconomyTxn | None:
    """The transaction an earlier copy of this request made, if any. Call after taking the locks."""
    if request_id is None:
        return None
    return db.scalar(select(EconomyTxn).where(EconomyTxn.campaign_id == campaign_id,
                                              EconomyTxn.request_id == request_id))


class Writer:
    """Collects one transaction's entries, then checks nothing ends below zero before writing."""

    def __init__(self, db: Session, txn: EconomyTxn, curs: dict[str, Currency]):
        self.db = db
        self.txn = txn
        self.curs = curs
        self.by_cur_id = {c.id: c for c in curs.values()}
        self.items: list[InventoryEntry] = []
        self.money: list[LedgerEntry] = []
        db.add(txn)
        db.flush()

    def item(self, char_id: uuid.UUID, item_id: uuid.UUID, qty: int, reason: str,
             corrects_id: uuid.UUID | None = None, kind: str | None = None) -> None:
        if qty:
            self.items.append(InventoryEntry(
                campaign_id=self.txn.campaign_id, character_id=char_id, item_id=item_id, quantity=qty,
                kind=kind or self.txn.kind, reason=reason, author_id=self.txn.author_id, txn_id=self.txn.id,
                corrects_id=corrects_id,
            ))

    def coins(self, char_id: uuid.UUID, currency_id: uuid.UUID, amount: int, reason: str,
              corrects_id: uuid.UUID | None = None) -> None:
        if amount:
            self.money.append(LedgerEntry(
                campaign_id=self.txn.campaign_id, character_id=char_id, currency_id=currency_id, amount=amount,
                kind=LEDGER_KIND[TxnKind(self.txn.kind)].value, reason=reason, author_id=self.txn.author_id,
                adventure_id=self.txn.adventure_id, transfer_group=self.txn.id, corrects_id=corrects_id,
            ))

    def commit_checks(self, chars: dict[uuid.UUID, Character], allow_negative_coins: bool = False) -> None:
        """Refuse (409) if any character would hold fewer than zero of an item or currency.

        Only lines this transaction lowers are checked, so a DM grant to someone already in debt works.
        The caller must hold the character locks.
        """
        item_delta: dict[tuple[uuid.UUID, uuid.UUID], int] = defaultdict(int)
        for e in self.items:
            item_delta[(e.character_id, e.item_id)] += e.quantity
        coin_delta: dict[tuple[uuid.UUID, uuid.UUID], int] = defaultdict(int)
        for e in self.money:
            coin_delta[(e.character_id, e.currency_id)] += e.amount
        lowered_items = {k: v for k, v in item_delta.items() if v < 0}
        if lowered_items:
            have = holdings(self.db, {c for c, _ in lowered_items})
            for (cid, item_id), d in lowered_items.items():
                if have[cid].get(item_id, 0) + d < 0:
                    name = self.db.get(Item, item_id).name
                    raise HTTPException(409, f"{chars[cid].name} doesn't have {-d} × {name}"
                                             f" (has {have[cid].get(item_id, 0)})")
        lowered_coins = {k: v for k, v in coin_delta.items() if v < 0}
        if lowered_coins and not allow_negative_coins:
            bal = balances(self.db, [chars[c] for c, _ in lowered_coins])
            for (cid, cur_id), d in lowered_coins.items():
                cur = self.by_cur_id[cur_id]
                if bal[cid].get(cur.key, 0) + d < 0:
                    raise HTTPException(409, f"{chars[cid].name} doesn't have {-d:,} {cur.key}"
                                             f" (has {bal[cid].get(cur.key, 0):,})")
        self.db.add_all(self.items)
        self.db.add_all(self.money)
        self.db.flush()


def reverse(db: Session, txn: EconomyTxn, author_id: uuid.UUID, reason: str,
            curs: dict[str, Currency]) -> Writer:
    """Undo a transaction with opposite entries. The caller locks `txn` first."""
    if txn.kind == TxnKind.reversal.value:
        raise HTTPException(409, "A reversal can't be reversed; make a new grant instead")
    if txn.reversed_at is not None:
        raise HTTPException(409, "This has already been reversed")
    inv = list(db.scalars(select(InventoryEntry).where(InventoryEntry.txn_id == txn.id)))
    money = list(db.scalars(select(LedgerEntry).where(LedgerEntry.transfer_group == txn.id)))
    # A DM may already have corrected one of the money lines from the purse history.
    corrected = set(db.scalars(select(LedgerEntry.corrects_id).where(
        LedgerEntry.corrects_id.in_([e.id for e in money]))))
    chars = lock_characters(db, {e.character_id for e in inv} | {e.character_id for e in money})
    rev = EconomyTxn(campaign_id=txn.campaign_id, kind=TxnKind.reversal.value, character_id=txn.character_id,
                     author_id=author_id, adventure_id=txn.adventure_id, reverses_id=txn.id, shop_id=txn.shop_id,
                     summary=f"Reversed: {txn.summary} ({reason})")
    w = Writer(db, rev, curs)
    for e in inv:
        w.item(e.character_id, e.item_id, -e.quantity, f"Reversed: {reason}", corrects_id=e.id)
    for e in money:
        if e.id not in corrected:
            w.coins(e.character_id, e.currency_id, -e.amount, f"Reversed: {reason}", corrects_id=e.id)
    w.commit_checks(chars)
    if txn.kind == TxnKind.purchase.value and txn.shop_id:
        # Put limited stock back on the shelf.
        for e in inv:
            line = db.scalar(select(ShopStock).where(ShopStock.shop_id == txn.shop_id, ShopStock.item_id == e.item_id)
                             .with_for_update())
            if line is not None and line.stock is not None:
                line.stock += e.quantity
    txn.reversed_at = utcnow()
    return w
