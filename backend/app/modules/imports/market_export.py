"""The market in the import format: for backups, for moving content between campaigns, and (filled
with a few examples) as the downloadable templates. Whatever this writes, the market import reads."""
import csv
import io
import json
import uuid
import zipfile

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.economy.models import Item, LootEntry, LootTable, Shop, ShopStock
from app.modules.hubs.models import Hub
from app.modules.ledger.models import Currency

COLUMNS: dict[str, list[str]] = {
    "currencies": ["key", "name", "transferable"],
    "items": ["name", "category", "rarity", "value", "currency", "attunement", "consumable", "dm_only",
              "description"],
    "shops": ["name", "keeper", "hub", "visible", "open", "buys_items", "sell_rate", "description"],
    "stock": ["shop", "item", "price", "currency", "stock"],
    "loot_tables": ["name", "rolls", "description"],
    "loot": ["table", "item", "currency", "qty", "weight", "always"],
}

# Small worked examples, shipped as the templates. Keep them importable (a test imports them).
EXAMPLE: dict[str, list[dict]] = {
    "currencies": [
        {"key": "sp", "name": "Silver", "transferable": "yes"},
        {"key": "cp", "name": "Copper", "transferable": "yes"},
    ],
    "items": [
        {"name": "Potion of Healing", "category": "potion", "rarity": "common", "value": "50", "currency": "gp",
         "consumable": "yes", "description": "Regain 2d4 + 2 hit points."},
        {"name": "Rope, hempen (50 feet)", "category": "gear", "value": "1", "currency": "gp"},
        {"name": "Torch", "category": "gear", "value": "1", "currency": "cp", "consumable": "yes"},
        {"name": "Longsword", "category": "weapon", "value": "15 gp", "description": "1d8 slashing, versatile (1d10)."},
        {"name": "Cloak of Elvenkind", "category": "wondrous", "rarity": "uncommon", "value": "500",
         "currency": "gp", "attunement": "yes", "dm_only": "yes",
         "description": "Advantage on Dexterity (Stealth) checks while the hood is up."},
        {"name": "Saltfen Pearl", "category": "treasure", "value": "100", "currency": "gp",
         "description": "A grey pearl from the fens."},
    ],
    "shops": [
        {"name": "The Salted Anchor", "keeper": "Marta Grell", "hub": "Saltmarsh", "visible": "yes",
         "open": "yes", "buys_items": "yes", "sell_rate": "50", "description": "Ship's chandler and general goods."},
        {"name": "Hedge Witch's Hut", "keeper": "Old Nan", "sell_rate": "25",
         "description": "Potions, if you ask nicely."},
    ],
    "stock": [
        {"shop": "The Salted Anchor", "item": "Rope, hempen (50 feet)", "stock": ""},
        {"shop": "The Salted Anchor", "item": "Torch", "price": "2", "currency": "cp", "stock": "40"},
        {"shop": "The Salted Anchor", "item": "Longsword", "price": "18 gp", "stock": "2"},
        {"shop": "Hedge Witch's Hut", "item": "Potion of Healing", "price": "60", "currency": "gp", "stock": "3"},
    ],
    "loot_tables": [
        {"name": "Fen bandit pockets", "rolls": "2", "description": "What a bandit carries."},
    ],
    "loot": [
        {"table": "Fen bandit pockets", "currency": "gp", "qty": "2d6", "always": "yes"},
        {"table": "Fen bandit pockets", "item": "Potion of Healing", "qty": "1", "weight": "1"},
        {"table": "Fen bandit pockets", "item": "Torch", "qty": "1-3", "weight": "4"},
        {"table": "Fen bandit pockets", "item": "Saltfen Pearl", "qty": "1", "weight": "1"},
        {"table": "Fen bandit pockets", "currency": "sp", "qty": "5-30", "weight": "3"},
    ],
}


def _yn(v: bool) -> str:
    return "yes" if v else "no"


def market_rows(db: Session, campaign_id: uuid.UUID, *, include_archived: bool = False) -> dict[str, list[dict]]:
    curs = {c.id: c for c in db.scalars(select(Currency).where(Currency.campaign_id == campaign_id)
                                        .order_by(Currency.position, Currency.name))}
    key = {i: c.key for i, c in curs.items()}
    hubs = {h.id: h.name for h in db.scalars(select(Hub).where(Hub.campaign_id == campaign_id))}
    q = select(Item).where(Item.campaign_id == campaign_id).order_by(Item.category, Item.name)
    if not include_archived:
        q = q.where(Item.archived.is_(False))
    items = list(db.scalars(q))
    names = {i.id: i.name for i in db.scalars(select(Item).where(Item.campaign_id == campaign_id))}
    shops = list(db.scalars(select(Shop).where(Shop.campaign_id == campaign_id).order_by(Shop.name)))
    tables = list(db.scalars(select(LootTable).where(LootTable.campaign_id == campaign_id).order_by(LootTable.name)))
    out: dict[str, list[dict]] = {k: [] for k in COLUMNS}
    out["currencies"] = [{"key": c.key, "name": c.name, "transferable": _yn(c.transferable)}
                         for c in curs.values() if not c.system]
    out["items"] = [{
        "name": i.name, "category": i.category, "rarity": i.rarity, "value": i.value,
        "currency": key.get(i.value_currency_id, "gp"), "attunement": _yn(i.attunement),
        "consumable": _yn(i.consumable), "dm_only": _yn(i.dm_only), "description": i.description,
    } for i in items]
    for s in shops:
        out["shops"].append({
            "name": s.name, "keeper": s.keeper, "hub": hubs.get(s.hub_id, "") if s.hub_id else "",
            "visible": _yn(s.visible), "open": _yn(s.is_open), "buys_items": _yn(s.buys_items),
            "sell_rate": s.sell_rate, "description": s.description,
        })
        for ln in db.scalars(select(ShopStock).where(ShopStock.shop_id == s.id).order_by(ShopStock.position)):
            out["stock"].append({"shop": s.name, "item": names.get(ln.item_id, ""), "price": ln.price,
                                 "currency": key.get(ln.currency_id, ""), "stock": "" if ln.stock is None else ln.stock})
    for t in tables:
        out["loot_tables"].append({"name": t.name, "rolls": t.rolls, "description": t.description})
        for ln in db.scalars(select(LootEntry).where(LootEntry.table_id == t.id).order_by(LootEntry.position)):
            out["loot"].append({
                "table": t.name, "item": names.get(ln.item_id, "") if ln.item_id else "",
                "currency": key.get(ln.currency_id, "") if ln.currency_id else "",
                "qty": str(ln.min_qty) if ln.min_qty == ln.max_qty else f"{ln.min_qty}-{ln.max_qty}",
                "weight": ln.weight, "always": _yn(ln.always),
            })
    return out


def _cell(v) -> str:
    # Spreadsheet formula injection: a leading = + - @ makes Excel run the cell. The import strips the '.
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def to_csv_zip(rows: dict[str, list[dict]], folder: str = "market") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for kind, cols in COLUMNS.items():
            s = io.StringIO()
            w = csv.writer(s)
            w.writerow(cols)
            for r in rows.get(kind, []):
                w.writerow([_cell(r.get(c, "")) for c in cols])
            # BOM so Excel opens accented names correctly.
            z.writestr(f"{folder}/{kind}.csv", "\ufeff" + s.getvalue())
    return buf.getvalue()


def to_json(rows: dict[str, list[dict]]) -> str:
    """Nested form: stock inside its shop, lines inside their loot table. Empty cells left out."""
    def clean(r: dict, drop: str = "") -> dict:
        return {k: v for k, v in r.items() if v not in ("", None) and k != drop}

    stock: dict[str, list] = {}
    for r in rows.get("stock", []):
        stock.setdefault(r["shop"], []).append(clean(r, "shop"))
    lines: dict[str, list] = {}
    for r in rows.get("loot", []):
        lines.setdefault(r["table"], []).append(clean(r, "table"))
    doc = {
        "currencies": [clean(r) for r in rows.get("currencies", [])],
        "items": [clean(r) for r in rows.get("items", [])],
        "shops": [{**clean(r), "stock": stock.get(r["name"], [])} for r in rows.get("shops", [])],
        "loot_tables": [{**clean(r), "lines": lines.pop(r["name"], [])} for r in rows.get("loot_tables", [])],
    }
    for name, ls in lines.items():  # lines whose table has no settings row
        doc["loot_tables"].append({"name": name, "lines": ls})
    return json.dumps(doc, indent=2, ensure_ascii=False)
