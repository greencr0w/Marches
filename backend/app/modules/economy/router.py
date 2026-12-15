import random
import uuid
from collections import defaultdict

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.deps import DB, CurrentUser, Membership, get_membership, require
from app.core.events import publish
from app.modules.adventures.models import Adventure
from app.modules.campaigns.models import Role
from app.modules.characters.models import PUBLIC_STATUSES, Character, CharacterStatus
from app.modules.discord.outbox import post as discord_post
from app.modules.discord.service import mention as discord_mention
from app.modules.economy.models import EconomyTxn, InventoryEntry, Item, LootEntry, LootTable, TxnKind
from app.modules.economy.schemas import (
    GrantIn,
    HoldingOut,
    InventoryOut,
    InvEntryOut,
    ItemIn,
    ItemOut,
    ItemPatch,
    ItemQty,
    LootLineOut,
    LootTableIn,
    LootTableOut,
    RemoveIn,
    ReverseIn,
    RollOut,
    TxnOut,
)
from app.modules.economy.service import Writer, existing_txn, holdings, lock_characters, reverse
from app.modules.ledger.models import GOLD, XP, Currency, LedgerEntry
from app.modules.ledger.service import currencies
from app.modules.notifications.service import flush_events, notify
from app.modules.users.models import User

router = APIRouter(tags=["economy"])


# ---- helpers ----------------------------------------------------------------


def cur_map(db: Session, campaign_id: uuid.UUID) -> dict[str, Currency]:
    return {c.key: c for c in currencies(db, campaign_id)}


def item_out(i: Item, cur_keys: dict[uuid.UUID, str]) -> ItemOut:
    return ItemOut(id=i.id, name=i.name, category=i.category, rarity=i.rarity, description=i.description,
                   value=i.value, value_currency=cur_keys.get(i.value_currency_id, GOLD) if i.value_currency_id
                   else GOLD, attunement=i.attunement, consumable=i.consumable, dm_only=i.dm_only,
                   archived=i.archived)


def items_out(db: Session, items: list[Item]) -> list[ItemOut]:
    if not items:
        return []
    keys = {c.id: c.key for c in currencies(db, items[0].campaign_id)}
    return [item_out(i, keys) for i in items]


def load_char(db: Session, char_id: uuid.UUID, user: User) -> tuple[Character, Membership]:
    c = db.get(Character, char_id)
    if c is None:
        raise HTTPException(404, "Character not found")
    m = get_membership(db, c.campaign_id, user)
    if not (m.is_dm or c.owner_id == user.id):
        raise HTTPException(404, "Character not found")
    return c, m


def can_see_inventory(c: Character, m: Membership) -> bool:
    """Owner and DMs always; other players unless the owner hid the inventory section."""
    if m.is_dm or c.owner_id == m.user.id:
        return True
    return c.status in PUBLIC_STATUSES and "inventory" not in (c.hidden_sections or [])


def load_item(db: Session, item_id: uuid.UUID, campaign_id: uuid.UUID) -> Item:
    i = db.get(Item, item_id)
    if i is None or i.campaign_id != campaign_id:
        raise HTTPException(422, "Unknown item")
    return i


def currency_for(curs: dict[str, Currency], key: str, *, movable: bool = False) -> Currency:
    cur = curs.get(key)
    if cur is None:
        raise HTTPException(422, f"Unknown currency: {key}")
    if movable and (cur.key == XP or not cur.transferable):
        raise HTTPException(422, f"{cur.name} can't be traded")
    return cur


def summary(item_lines: list[tuple[str, int]], coins: dict[str, int]) -> str:
    parts = [f"{q} × {n}" if q != 1 else n for n, q in item_lines]
    parts += [f"{v:,} {'XP' if k == XP else k}" for k, v in coins.items() if v]
    return ", ".join(parts) or "nothing"


def txns_out(db: Session, txns: list[EconomyTxn], char_id: uuid.UUID | None = None) -> list[TxnOut]:
    """Transactions with their lines; with char_id, only the lines that touch that character."""
    if not txns:
        return []
    ids = [t.id for t in txns]
    inv_q = select(InventoryEntry).where(InventoryEntry.txn_id.in_(ids)).order_by(InventoryEntry.created_at)
    money_q = select(LedgerEntry).where(LedgerEntry.transfer_group.in_(ids))
    if char_id:
        inv_q = inv_q.where(InventoryEntry.character_id == char_id)
        money_q = money_q.where(LedgerEntry.character_id == char_id)
    inv = list(db.scalars(inv_q))
    money = list(db.scalars(money_q))
    names = {i.id: i.name for i in db.scalars(select(Item).where(Item.id.in_({e.item_id for e in inv})))}
    keys = {c.id: c.key for c in currencies(db, txns[0].campaign_id)}
    authors = {u.id: u.display_name for u in db.scalars(select(User).where(
        User.id.in_({t.author_id for t in txns if t.author_id} | {e.author_id for e in inv if e.author_id})))}
    by_txn: dict[uuid.UUID, list[InvEntryOut]] = defaultdict(list)
    for e in inv:
        by_txn[e.txn_id].append(InvEntryOut(
            id=e.id, created_at=e.created_at, item_id=e.item_id, item_name=names.get(e.item_id, "?"),
            quantity=e.quantity, kind=e.kind, reason=e.reason,
            author_name=authors.get(e.author_id) if e.author_id else None))
    coins: dict[uuid.UUID, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for e in money:
        coins[e.transfer_group][keys.get(e.currency_id, "?")] += e.amount
    return [TxnOut(id=t.id, created_at=t.created_at, kind=t.kind, summary=t.summary,
                   author_name=authors.get(t.author_id) if t.author_id else None, character_id=t.character_id,
                   adventure_id=t.adventure_id, reversed=t.reversed_at is not None, reverses_id=t.reverses_id,
                   items=by_txn.get(t.id, []), money={k: v for k, v in coins[t.id].items() if v})
            for t in txns]


def done(db: Session, campaign_id: uuid.UUID) -> None:
    db.commit()
    flush_events(db)
    publish(campaign_id, "characters.updated")


def replay(db: Session, txn: EconomyTxn, char_id: uuid.UUID | None) -> TxnOut:
    """Answer a repeated request with what the first one did."""
    db.rollback()  # let go of the locks
    return txns_out(db, [txn], char_id)[0]


# ---- catalogue --------------------------------------------------------------


@router.get("/campaigns/{campaign_id}/items", response_model=list[ItemOut])
def list_items(campaign_id: uuid.UUID, user: CurrentUser, db: DB, archived: bool = False) -> list[ItemOut]:
    m = get_membership(db, campaign_id, user)
    q = select(Item).where(Item.campaign_id == campaign_id).order_by(Item.category, Item.name)
    if not (archived and m.is_dm):
        q = q.where(Item.archived.is_(False))
    if not m.is_dm:
        q = q.where(Item.dm_only.is_(False))
    return items_out(db, list(db.scalars(q)))


def _apply_currency(db: Session, item: Item, key: str | None) -> None:
    if key is not None:
        item.value_currency_id = currency_for(cur_map(db, item.campaign_id), key).id


@router.post("/campaigns/{campaign_id}/items", response_model=ItemOut, status_code=201)
def create_item(campaign_id: uuid.UUID, body: ItemIn, user: CurrentUser, db: DB) -> ItemOut:
    require(get_membership(db, campaign_id, user), Role.dm)
    data = body.model_dump(exclude={"value_currency"})
    item = Item(campaign_id=campaign_id, created_by_id=user.id, **data)
    _apply_currency(db, item, body.value_currency)
    db.add(item)
    db.flush()
    audit(db, "item.create", actor_id=user.id, campaign_id=campaign_id, target_type="item", target_id=item.id,
          name=item.name)
    db.commit()
    publish(campaign_id, "items.updated")
    return items_out(db, [item])[0]


@router.patch("/items/{item_id}", response_model=ItemOut)
def update_item(item_id: uuid.UUID, body: ItemPatch, user: CurrentUser, db: DB) -> ItemOut:
    item = db.get(Item, item_id)
    if item is None:
        raise HTTPException(404, "Item not found")
    require(get_membership(db, item.campaign_id, user), Role.dm)
    changes = body.model_dump(exclude_unset=True)
    _apply_currency(db, item, changes.pop("value_currency", None))
    for k, v in changes.items():
        setattr(item, k, v)
    audit(db, "item.update", actor_id=user.id, campaign_id=item.campaign_id, target_type="item",
          target_id=item.id, **{k: v for k, v in changes.items() if k != "description"})
    db.commit()
    publish(item.campaign_id, "items.updated")
    return items_out(db, [item])[0]


@router.delete("/items/{item_id}", status_code=204)
def delete_item(item_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    item = db.get(Item, item_id)
    if item is None:
        raise HTTPException(404, "Item not found")
    require(get_membership(db, item.campaign_id, user), Role.dm)
    if db.scalar(select(InventoryEntry.id).where(InventoryEntry.item_id == item.id).limit(1)):
        raise HTTPException(409, "Someone has owned this item, so it stays in the history. Archive it instead.")
    audit(db, "item.delete", actor_id=user.id, campaign_id=item.campaign_id, target_type="item",
          target_id=item.id, name=item.name)
    db.delete(item)
    db.commit()
    publish(item.campaign_id, "items.updated")


# ---- inventories ------------------------------------------------------------


@router.get("/characters/{char_id}/inventory", response_model=InventoryOut)
def inventory(char_id: uuid.UUID, user: CurrentUser, db: DB, limit: int = 100) -> InventoryOut:
    """What a character carries. Other players get the items only; the history stays with owner and DMs."""
    c = db.get(Character, char_id)
    m = get_membership(db, c.campaign_id, user) if c else None
    if c is None or m is None or not can_see_inventory(c, m):
        raise HTTPException(404, "Character not found")
    held = holdings(db, [c.id])[c.id]
    items = items_out(db, list(db.scalars(select(Item).where(Item.id.in_(held)).order_by(Item.category, Item.name))))
    if not (m.is_dm or c.owner_id == user.id):
        return InventoryOut(holdings=[HoldingOut(item=i, quantity=held[i.id]) for i in items], history=[])
    touched = select(InventoryEntry.txn_id).where(InventoryEntry.character_id == c.id).union(
        select(LedgerEntry.transfer_group).where(LedgerEntry.character_id == c.id,
                                                 LedgerEntry.transfer_group.is_not(None)))
    txns = list(db.scalars(select(EconomyTxn).where(EconomyTxn.id.in_(touched))
                           .order_by(EconomyTxn.created_at.desc()).limit(min(max(limit, 1), 500))))
    return InventoryOut(holdings=[HoldingOut(item=i, quantity=held[i.id]) for i in items],
                        history=txns_out(db, txns, c.id))


def _post_loot(db: Session, c: Character, text: str, campaign_id: uuid.UUID) -> None:
    owner = db.get(User, c.owner_id) if c.owner_id else None
    mention = discord_mention(owner) if owner else ""
    discord_post(db, campaign_id, "rewards_channel_id",
                 f"🎁 **{c.name}**{f' ({mention})' if mention else ''} received {text}")


@router.post("/characters/{char_id}/inventory/grant", response_model=TxnOut, status_code=201)
def grant(char_id: uuid.UUID, body: GrantIn, user: CurrentUser, db: DB) -> TxnOut:
    c, m = load_char(db, char_id, user)
    require(m, Role.dm)
    if not body.items and not body.currencies:
        raise HTTPException(422, "Nothing to hand out")
    curs = cur_map(db, c.campaign_id)
    lines = [(load_item(db, line.item_id, c.campaign_id), line.quantity) for line in body.items]
    coins = [(currency_for(curs, k), v) for k, v in body.currencies.items()]
    if body.adventure_id:
        adv = db.get(Adventure, body.adventure_id)
        if adv is None or adv.campaign_id != c.campaign_id:
            raise HTTPException(422, "Unknown adventure")
    chars = lock_characters(db, [c.id])
    if (prev := existing_txn(db, c.campaign_id, body.request_id)) is not None:
        return replay(db, prev, c.id)
    if c.status not in (CharacterStatus.active.value, CharacterStatus.missing.value):
        raise HTTPException(409, "Only active characters can receive items")
    text = summary([(i.name, q) for i, q in lines], {cur.key: v for cur, v in coins})
    kind = TxnKind.loot if body.loot else TxnKind.grant
    txn = EconomyTxn(campaign_id=c.campaign_id, kind=kind.value, character_id=c.id, author_id=user.id,
                     adventure_id=body.adventure_id, request_id=body.request_id, summary=f"{text} ({body.reason})")
    w = Writer(db, txn, curs)
    for item, q in lines:
        w.item(c.id, item.id, q, body.reason)
    for cur, v in coins:
        w.coins(c.id, cur.id, v, body.reason)
    w.commit_checks(chars)
    notify(db, c.owner_id, c.campaign_id, "inventory.grant", f"{c.name} received {text} ({body.reason}).",
           f"/c/{c.campaign_id}/characters/{c.id}")
    if body.loot:
        _post_loot(db, c, f"{text}. {body.reason}", c.campaign_id)
    audit(db, f"inventory.{kind.value}", actor_id=user.id, campaign_id=c.campaign_id, target_type="character",
          target_id=c.id, txn=txn.id, summary=text)
    done(db, c.campaign_id)
    return txns_out(db, [txn], c.id)[0]


@router.post("/characters/{char_id}/inventory/remove", response_model=TxnOut, status_code=201)
def remove(char_id: uuid.UUID, body: RemoveIn, user: CurrentUser, db: DB) -> TxnOut:
    """A player marks an item used or thrown away; a DM can also take one away."""
    c, m = load_char(db, char_id, user)
    if body.how == "removed":
        require(m, Role.dm)
        if not body.reason.strip():
            raise HTTPException(422, "Say why it was taken away")
    item = load_item(db, body.item_id, c.campaign_id)
    chars = lock_characters(db, [c.id])
    if (prev := existing_txn(db, c.campaign_id, body.request_id)) is not None:
        return replay(db, prev, c.id)
    if c.status != CharacterStatus.active.value and not m.is_dm:
        raise HTTPException(409, "Only active characters can do that")
    verb = {"used": "Used", "discarded": "Discarded", "removed": "Taken away"}[body.how]
    reason = f"{verb}{f': {body.reason}' if body.reason else ''}"
    kind = TxnKind.remove if body.how == "removed" else TxnKind.use
    txn = EconomyTxn(campaign_id=c.campaign_id, kind=kind.value, character_id=c.id, author_id=user.id,
                     request_id=body.request_id, summary=f"{verb} {summary([(item.name, body.quantity)], {})}")
    w = Writer(db, txn, cur_map(db, c.campaign_id))
    w.item(c.id, item.id, -body.quantity, reason, kind=body.how)
    w.commit_checks(chars)
    if body.how == "removed":
        notify(db, c.owner_id, c.campaign_id, "inventory.remove",
               f"{c.name}: {body.quantity} × {item.name} was taken away ({body.reason}).",
               f"/c/{c.campaign_id}/characters/{c.id}")
    audit(db, f"inventory.{body.how}", actor_id=user.id, campaign_id=c.campaign_id, target_type="character",
          target_id=c.id, item=item.name, quantity=body.quantity)
    done(db, c.campaign_id)
    return txns_out(db, [txn], c.id)[0]


@router.get("/campaigns/{campaign_id}/economy/activity", response_model=list[TxnOut])
def activity(campaign_id: uuid.UUID, user: CurrentUser, db: DB, limit: int = 100) -> list[TxnOut]:
    """Every purchase, sale, trade and hand-out in the campaign, newest first. DMs only."""
    require(get_membership(db, campaign_id, user), Role.dm)
    txns = list(db.scalars(select(EconomyTxn).where(EconomyTxn.campaign_id == campaign_id)
                           .order_by(EconomyTxn.created_at.desc()).limit(min(max(limit, 1), 500))))
    return txns_out(db, txns)


@router.post("/economy/txns/{txn_id}/reverse", response_model=TxnOut, status_code=201)
def reverse_txn(txn_id: uuid.UUID, body: ReverseIn, user: CurrentUser, db: DB) -> TxnOut:
    """Undo a hand-out, purchase, sale or trade with opposite entries. The original stays in the history."""
    txn = db.scalar(select(EconomyTxn).where(EconomyTxn.id == txn_id).with_for_update())
    if txn is None:
        raise HTTPException(404, "Not found")
    require(get_membership(db, txn.campaign_id, user), Role.dm)
    w = reverse(db, txn, user.id, body.reason, cur_map(db, txn.campaign_id))
    for cid in {e.character_id for e in w.items} | {e.character_id for e in w.money}:
        ch = db.get(Character, cid)
        if ch is not None:
            notify(db, ch.owner_id, txn.campaign_id, "inventory.reverse",
                   f"{ch.name}: “{txn.summary}” was reversed ({body.reason}).",
                   f"/c/{txn.campaign_id}/characters/{ch.id}")
    audit(db, "economy.reverse", actor_id=user.id, campaign_id=txn.campaign_id, target_type="economy_txn",
          target_id=txn.id, reason=body.reason)
    done(db, txn.campaign_id)
    return txns_out(db, [w.txn])[0]


# ---- loot tables ------------------------------------------------------------


def _table_out(db: Session, t: LootTable) -> LootTableOut:
    lines = list(db.scalars(select(LootEntry).where(LootEntry.table_id == t.id).order_by(LootEntry.position)))
    names = {i.id: i.name for i in db.scalars(select(Item).where(Item.id.in_({ln.item_id for ln in lines})))}
    keys = {c.id: c.key for c in currencies(db, t.campaign_id)}
    return LootTableOut(id=t.id, name=t.name, description=t.description, rolls=t.rolls, lines=[
        LootLineOut(id=ln.id, item_id=ln.item_id, item_name=names.get(ln.item_id),
                    currency=keys.get(ln.currency_id) if ln.currency_id else None, min_qty=ln.min_qty,
                    max_qty=ln.max_qty, weight=ln.weight, always=ln.always)
        for ln in lines])


def _set_lines(db: Session, t: LootTable, body: LootTableIn) -> None:
    curs = cur_map(db, t.campaign_id)
    for old in db.scalars(select(LootEntry).where(LootEntry.table_id == t.id)):
        db.delete(old)
    for n, ln in enumerate(body.lines):
        db.add(LootEntry(
            table_id=t.id, item_id=load_item(db, ln.item_id, t.campaign_id).id if ln.item_id else None,
            currency_id=currency_for(curs, ln.currency).id if ln.currency else None, min_qty=ln.min_qty,
            max_qty=ln.max_qty, weight=ln.weight, always=ln.always, position=n))


def _load_table(db: Session, table_id: uuid.UUID, user: User) -> LootTable:
    t = db.get(LootTable, table_id)
    if t is None:
        raise HTTPException(404, "Loot table not found")
    require(get_membership(db, t.campaign_id, user), Role.dm)
    return t


@router.get("/campaigns/{campaign_id}/loot-tables", response_model=list[LootTableOut])
def list_tables(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> list[LootTableOut]:
    require(get_membership(db, campaign_id, user), Role.dm)
    tables = db.scalars(select(LootTable).where(LootTable.campaign_id == campaign_id).order_by(LootTable.name))
    return [_table_out(db, t) for t in tables]


@router.post("/campaigns/{campaign_id}/loot-tables", response_model=LootTableOut, status_code=201)
def create_table(campaign_id: uuid.UUID, body: LootTableIn, user: CurrentUser, db: DB) -> LootTableOut:
    require(get_membership(db, campaign_id, user), Role.dm)
    t = LootTable(campaign_id=campaign_id, name=body.name, description=body.description, rolls=body.rolls)
    db.add(t)
    db.flush()
    _set_lines(db, t, body)
    audit(db, "loot_table.create", actor_id=user.id, campaign_id=campaign_id, target_type="loot_table",
          target_id=t.id, name=t.name)
    db.commit()
    return _table_out(db, t)


@router.put("/loot-tables/{table_id}", response_model=LootTableOut)
def update_table(table_id: uuid.UUID, body: LootTableIn, user: CurrentUser, db: DB) -> LootTableOut:
    t = _load_table(db, table_id, user)
    t.name, t.description, t.rolls = body.name, body.description, body.rolls
    _set_lines(db, t, body)
    audit(db, "loot_table.update", actor_id=user.id, campaign_id=t.campaign_id, target_type="loot_table",
          target_id=t.id, name=t.name)
    db.commit()
    return _table_out(db, t)


@router.delete("/loot-tables/{table_id}", status_code=204)
def delete_table(table_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    t = _load_table(db, table_id, user)
    audit(db, "loot_table.delete", actor_id=user.id, campaign_id=t.campaign_id, target_type="loot_table",
          target_id=t.id, name=t.name)
    db.delete(t)
    db.commit()


def roll_table(lines: list[LootEntry], rolls: int, rng: random.Random) -> tuple[dict, dict]:
    items: dict[uuid.UUID, int] = defaultdict(int)
    coins: dict[uuid.UUID, int] = defaultdict(int)

    def take(ln: LootEntry) -> None:
        q = rng.randint(ln.min_qty, ln.max_qty)
        if ln.item_id:
            items[ln.item_id] += q
        elif ln.currency_id:
            coins[ln.currency_id] += q

    for ln in lines:
        if ln.always:
            take(ln)
    pool = [ln for ln in lines if not ln.always and ln.weight > 0]
    if pool:
        for ln in rng.choices(pool, weights=[ln.weight for ln in pool], k=rolls):
            take(ln)
    return items, coins


@router.post("/loot-tables/{table_id}/roll", response_model=RollOut)
def roll(table_id: uuid.UUID, user: CurrentUser, db: DB) -> RollOut:
    t = _load_table(db, table_id, user)
    lines = list(db.scalars(select(LootEntry).where(LootEntry.table_id == t.id)))
    items, coins = roll_table(lines, t.rolls, random.SystemRandom())
    keys = {c.id: c.key for c in currencies(db, t.campaign_id)}
    return RollOut(items=[ItemQty(item_id=k, quantity=v) for k, v in items.items() if v > 0],
                   currencies={keys[k]: v for k, v in coins.items() if v > 0 and k in keys})
