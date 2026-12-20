"""Shops: DM-stocked lists of items with their own prices. Buying and selling go through the ledger."""

import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.deps import DB, CurrentUser, Membership, get_membership, require
from app.core.events import publish
from app.modules.campaigns.models import Role
from app.modules.characters.models import Character, CharacterStatus
from app.modules.discord.outbox import post as discord_post
from app.modules.economy.models import EconomyTxn, Item, Shop, ShopStock, TxnKind
from app.modules.economy.router import (
    cur_map,
    currency_for,
    done,
    items_out,
    load_item,
    replay,
    summary,
    txns_out,
)
from app.modules.economy.schemas import (
    BuyIn,
    Quote,
    SellIn,
    ShopIn,
    ShopOut,
    ShopPatch,
    StockIn,
    StockOut,
    StockPatch,
    TxnOut,
)
from app.modules.economy.service import Writer, existing_txn, holdings, lock_characters
from app.modules.hubs.models import Hub
from app.modules.ledger.models import GOLD
from app.modules.ledger.service import currencies
from app.modules.users.models import User

router = APIRouter(tags=["shops"])


def buy_back(shop: Shop, unit_price: int) -> int:
    return unit_price * shop.sell_rate // 100 if shop.buys_items else 0


def sale_offer(db: Session, shop: Shop, item: Item) -> tuple[int, uuid.UUID | None]:
    """(price per item, currency id) this shop pays: a share of its own price, else of the listed value."""
    line = db.scalar(select(ShopStock).where(ShopStock.shop_id == shop.id, ShopStock.item_id == item.id))
    if line is not None:
        return buy_back(shop, line.price), line.currency_id
    cur_id = item.value_currency_id or cur_map(db, shop.campaign_id)[GOLD].id
    return buy_back(shop, item.value), cur_id


def shops_out(db: Session, shops: list[Shop]) -> list[ShopOut]:
    if not shops:
        return []
    lines = list(db.scalars(select(ShopStock).where(ShopStock.shop_id.in_([s.id for s in shops]))
                            .order_by(ShopStock.position)))
    items = {i.id: i for i in items_out(db, list(db.scalars(select(Item).where(Item.id.in_({ln.item_id for ln in lines})))))}
    keys = {c.id: c.key for c in currencies(db, shops[0].campaign_id)}
    hubs = {h.id: h.name for h in db.scalars(select(Hub).where(Hub.id.in_({s.hub_id for s in shops if s.hub_id})))}
    out = []
    for s in shops:
        stock = [StockOut(id=ln.id, item=items[ln.item_id], price=ln.price, currency=keys.get(ln.currency_id, "?"),
                          stock=ln.stock, buy_back=buy_back(s, ln.price))
                 for ln in lines if ln.shop_id == s.id and ln.item_id in items]
        stock.sort(key=lambda x: (x.item.category, x.item.name))
        out.append(ShopOut(id=s.id, name=s.name, description=s.description, keeper=s.keeper, hub_id=s.hub_id,
                           hub_name=hubs.get(s.hub_id) if s.hub_id else None, visible=s.visible,
                           is_open=s.is_open, buys_items=s.buys_items, sell_rate=s.sell_rate,
                           faction_id=s.faction_id, stock=stock))
    return out


def _players_see(db: Session, s: Shop) -> bool:
    if not s.visible:
        return False
    if s.hub_id is None:
        return True
    hub = db.get(Hub, s.hub_id)
    return hub is None or hub.discovered_at is not None


def _check_faction(db: Session, campaign_id: uuid.UUID, faction_id: uuid.UUID | None) -> None:
    from app.modules.factions.models import Faction

    if faction_id is not None and db.scalar(
        select(Faction.id).where(Faction.id == faction_id, Faction.campaign_id == campaign_id)
    ) is None:
        raise HTTPException(422, "Unknown faction")


def _check_hub(db: Session, campaign_id: uuid.UUID, hub_id: uuid.UUID | None) -> None:
    if hub_id is not None:
        hub = db.get(Hub, hub_id)
        if hub is None or hub.campaign_id != campaign_id:
            raise HTTPException(422, "Unknown hub")


def load_shop(db: Session, shop_id: uuid.UUID, user: User, *, dm: bool = False) -> tuple[Shop, Membership]:
    s = db.get(Shop, shop_id)
    if s is None:
        raise HTTPException(404, "Shop not found")
    m = get_membership(db, s.campaign_id, user)
    if not m.is_dm and not _players_see(db, s):
        raise HTTPException(404, "Shop not found")
    if dm:
        require(m, Role.dm)
    return s, m


def _changed(campaign_id: uuid.UUID) -> None:
    publish(campaign_id, "shops.updated")


# ---- shops and stock (DMs) --------------------------------------------------


@router.get("/campaigns/{campaign_id}/shops", response_model=list[ShopOut])
def list_shops(campaign_id: uuid.UUID, user: CurrentUser, db: DB, hub_id: uuid.UUID | None = None) -> list[ShopOut]:
    m = get_membership(db, campaign_id, user)
    q = select(Shop).where(Shop.campaign_id == campaign_id).order_by(Shop.name)
    if hub_id is not None:
        q = q.where(Shop.hub_id == hub_id)
    shops = list(db.scalars(q))
    if not m.is_dm:
        shops = [s for s in shops if _players_see(db, s)]
    return shops_out(db, shops)


@router.get("/shops/{shop_id}", response_model=ShopOut)
def get_shop(shop_id: uuid.UUID, user: CurrentUser, db: DB) -> ShopOut:
    s, _ = load_shop(db, shop_id, user)
    return shops_out(db, [s])[0]


@router.post("/campaigns/{campaign_id}/shops", response_model=ShopOut, status_code=201)
def create_shop(campaign_id: uuid.UUID, body: ShopIn, user: CurrentUser, db: DB) -> ShopOut:
    require(get_membership(db, campaign_id, user), Role.dm)
    _check_hub(db, campaign_id, body.hub_id)
    _check_faction(db, campaign_id, body.faction_id)
    s = Shop(campaign_id=campaign_id, **body.model_dump())
    db.add(s)
    db.flush()
    audit(db, "shop.create", actor_id=user.id, campaign_id=campaign_id, target_type="shop", target_id=s.id,
          name=s.name)
    db.commit()
    _changed(campaign_id)
    return shops_out(db, [s])[0]


@router.patch("/shops/{shop_id}", response_model=ShopOut)
def update_shop(shop_id: uuid.UUID, body: ShopPatch, user: CurrentUser, db: DB) -> ShopOut:
    s, _ = load_shop(db, shop_id, user, dm=True)
    changes = body.model_dump(exclude_unset=True)
    _check_hub(db, s.campaign_id, changes.get("hub_id"))
    _check_faction(db, s.campaign_id, changes.get("faction_id"))
    for k, v in changes.items():
        setattr(s, k, v)
    audit(db, "shop.update", actor_id=user.id, campaign_id=s.campaign_id, target_type="shop", target_id=s.id,
          **{k: str(v) if isinstance(v, uuid.UUID) else v for k, v in changes.items() if k != "description"})
    db.commit()
    _changed(s.campaign_id)
    return shops_out(db, [s])[0]


@router.delete("/shops/{shop_id}", status_code=204)
def delete_shop(shop_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    """Past purchases stay in everyone's history; they just no longer link to the shop."""
    s, _ = load_shop(db, shop_id, user, dm=True)
    audit(db, "shop.delete", actor_id=user.id, campaign_id=s.campaign_id, target_type="shop", target_id=s.id,
          name=s.name)
    db.delete(s)
    db.commit()
    _changed(s.campaign_id)


@router.post("/shops/{shop_id}/stock", response_model=ShopOut, status_code=201)
def add_stock(shop_id: uuid.UUID, body: StockIn, user: CurrentUser, db: DB) -> ShopOut:
    s, _ = load_shop(db, shop_id, user, dm=True)
    item = load_item(db, body.item_id, s.campaign_id)
    if db.scalar(select(ShopStock.id).where(ShopStock.shop_id == s.id, ShopStock.item_id == item.id)):
        raise HTTPException(409, f"{s.name} already sells {item.name}")
    curs = cur_map(db, s.campaign_id)
    cur_id = (currency_for(curs, body.currency).id if body.currency
              else item.value_currency_id or curs[GOLD].id)
    pos = len(list(db.scalars(select(ShopStock.id).where(ShopStock.shop_id == s.id))))
    db.add(ShopStock(shop_id=s.id, item_id=item.id, price=item.value if body.price is None else body.price,
                     currency_id=cur_id, stock=body.stock, position=pos))
    audit(db, "shop.stock", actor_id=user.id, campaign_id=s.campaign_id, target_type="shop", target_id=s.id,
          item=item.name)
    db.commit()
    _changed(s.campaign_id)
    return shops_out(db, [s])[0]


def _load_line(db: Session, stock_id: uuid.UUID, user: User) -> tuple[ShopStock, Shop]:
    line = db.get(ShopStock, stock_id)
    if line is None:
        raise HTTPException(404, "Not found")
    s, _ = load_shop(db, line.shop_id, user, dm=True)
    return line, s


@router.patch("/shop-stock/{stock_id}", response_model=ShopOut)
def update_stock(stock_id: uuid.UUID, body: StockPatch, user: CurrentUser, db: DB) -> ShopOut:
    line, s = _load_line(db, stock_id, user)
    db.refresh(line, with_for_update=True)  # don't interleave with a purchase counting the stock down
    if body.price is not None:
        line.price = body.price
    if body.currency is not None:
        line.currency_id = currency_for(cur_map(db, s.campaign_id), body.currency).id
    if body.unlimited:
        line.stock = None
    elif body.stock is not None:
        line.stock = body.stock
    db.commit()
    _changed(s.campaign_id)
    return shops_out(db, [s])[0]


@router.delete("/shop-stock/{stock_id}", status_code=204)
def remove_stock(stock_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    line, s = _load_line(db, stock_id, user)
    db.delete(line)
    db.commit()
    _changed(s.campaign_id)


# ---- buying and selling -----------------------------------------------------


def _customer(db: Session, char_id: uuid.UUID, shop: Shop, m: Membership) -> Character:
    c = db.get(Character, char_id)
    if c is None or c.campaign_id != shop.campaign_id or not (m.is_dm or c.owner_id == m.user.id):
        raise HTTPException(404, "Character not found")
    return c


def _check_open(c: Character, shop: Shop) -> None:
    if c.status != CharacterStatus.active.value:
        raise HTTPException(409, "Only active characters can trade at shops")
    if not shop.is_open:
        raise HTTPException(409, f"{shop.name} is closed")


def _announce(db: Session, shop: Shop, text: str) -> None:
    discord_post(db, shop.campaign_id, "market_channel_id", f"🛒 {text} at **{shop.name}**")


@router.post("/shops/{shop_id}/buy", response_model=TxnOut, status_code=201)
def buy(shop_id: uuid.UUID, body: BuyIn, user: CurrentUser, db: DB) -> TxnOut:
    shop, m = load_shop(db, shop_id, user)
    c = _customer(db, body.character_id, shop, m)
    # Characters first, then the shelf: the same order as reversals, so they can't deadlock.
    chars = lock_characters(db, [c.id])
    if (prev := existing_txn(db, shop.campaign_id, body.request_id)) is not None:
        return replay(db, prev, c.id)
    line = db.scalar(select(ShopStock).where(ShopStock.id == body.stock_id, ShopStock.shop_id == shop.id)
                     .with_for_update())
    if line is None:
        raise HTTPException(404, "That isn't sold here any more")
    db.refresh(shop)
    _check_open(c, shop)
    if line.stock is not None and line.stock < body.quantity:
        raise HTTPException(409, f"Only {line.stock} left" if line.stock else "Sold out")
    item = db.get(Item, line.item_id)
    curs = cur_map(db, shop.campaign_id)
    cur = next(x for x in curs.values() if x.id == line.currency_id)
    from app.modules.factions.service import price_percent

    pct = price_percent(db, shop.faction_id, c.id)
    total = -(-line.price * body.quantity * pct // 100)  # rounded up
    text = summary([(item.name, body.quantity)], {cur.key: total})
    txn = EconomyTxn(campaign_id=shop.campaign_id, kind=TxnKind.purchase.value, character_id=c.id,
                     author_id=user.id, shop_id=shop.id, request_id=body.request_id,
                     summary=f"Bought {summary([(item.name, body.quantity)], {})} at {shop.name}")
    w = Writer(db, txn, curs)
    w.item(c.id, item.id, body.quantity, f"Bought at {shop.name}")
    w.coins(c.id, cur.id, -total, f"Bought {summary([(item.name, body.quantity)], {})} at {shop.name}")
    w.commit_checks(chars)
    if line.stock is not None:
        line.stock -= body.quantity
    _announce(db, shop, f"**{c.name}** bought {text}")
    audit(db, "shop.buy", actor_id=user.id, campaign_id=shop.campaign_id, target_type="character",
          target_id=c.id, shop=shop.name, item=item.name, quantity=body.quantity, total=total, currency=cur.key)
    done(db, shop.campaign_id)
    _changed(shop.campaign_id)
    return txns_out(db, [txn], c.id)[0]


@router.post("/shops/{shop_id}/sell", response_model=TxnOut, status_code=201)
def sell(shop_id: uuid.UUID, body: SellIn, user: CurrentUser, db: DB) -> TxnOut:
    shop, m = load_shop(db, shop_id, user)
    c = _customer(db, body.character_id, shop, m)
    item = load_item(db, body.item_id, shop.campaign_id)
    chars = lock_characters(db, [c.id])
    if (prev := existing_txn(db, shop.campaign_id, body.request_id)) is not None:
        return replay(db, prev, c.id)
    db.refresh(shop)
    _check_open(c, shop)
    if not shop.buys_items:
        raise HTTPException(409, f"{shop.name} doesn't buy items")
    unit, cur_id = sale_offer(db, shop, item)
    if unit <= 0:
        raise HTTPException(409, f"{shop.name} won't pay anything for {item.name}")
    curs = cur_map(db, shop.campaign_id)
    cur = next(x for x in curs.values() if x.id == cur_id)
    total = unit * body.quantity
    what = summary([(item.name, body.quantity)], {})
    txn = EconomyTxn(campaign_id=shop.campaign_id, kind=TxnKind.sale.value, character_id=c.id, author_id=user.id,
                     shop_id=shop.id, request_id=body.request_id, summary=f"Sold {what} to {shop.name}")
    w = Writer(db, txn, curs)
    w.item(c.id, item.id, -body.quantity, f"Sold to {shop.name}")
    w.coins(c.id, cur.id, total, f"Sold {what} to {shop.name}")
    w.commit_checks(chars)
    _announce(db, shop, f"**{c.name}** sold {what} for {total:,} {cur.key}")
    audit(db, "shop.sell", actor_id=user.id, campaign_id=shop.campaign_id, target_type="character",
          target_id=c.id, shop=shop.name, item=item.name, quantity=body.quantity, total=total, currency=cur.key)
    done(db, shop.campaign_id)
    return txns_out(db, [txn], c.id)[0]


@router.get("/shops/{shop_id}/quotes", response_model=list[Quote])
def quotes(shop_id: uuid.UUID, character_id: uuid.UUID, user: CurrentUser, db: DB) -> list[Quote]:
    """What this shop would pay for each thing the character carries."""
    shop, m = load_shop(db, shop_id, user)
    c = _customer(db, character_id, shop, m)
    keys = {x.id: x.key for x in currencies(db, shop.campaign_id)}
    out = []
    for item_id in holdings(db, [c.id])[c.id]:
        item = db.get(Item, item_id)
        unit, cur_id = sale_offer(db, shop, item)
        if unit > 0:
            out.append(Quote(item_id=item_id, price=unit, currency=keys.get(cur_id, GOLD)))
    return out
