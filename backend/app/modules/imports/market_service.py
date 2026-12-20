"""Turn market rows (see market_parse) into currencies, catalogue items, shops, shop stock and loot tables.

As with the westmarches.games import, the preview and the real import run the same code and the
preview is rolled back, so the preview is exactly what an import would do. Things are matched by
name (case ignored): with on_existing="skip" anything already in Marches is left alone; with
"update" the cells the file fills in replace what is there and blank cells keep the current value.
A loot table's lines are replaced as a whole when the file lists lines for it. A row with a problem
is reported and left out; the rest still imports.
"""
import re
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import Membership
from app.modules.economy.models import Item, LootEntry, LootTable, Shop, ShopStock
from app.modules.hubs.models import Hub
from app.modules.imports.market_parse import MarketBundle
from app.modules.ledger.models import GOLD, LEVELS, XP, Currency
from app.modules.ledger.service import ensure_system_currencies
from app.modules.users.models import User

SECTIONS = ("currencies", "items", "shops", "stock", "loot_tables")
RARITIES = {"common": "common", "uncommon": "uncommon", "rare": "rare", "veryrare": "very rare",
            "legendary": "legendary", "artifact": "artifact", "artefact": "artifact", "varies": "",
            "rarityvaries": "", "none": "", "mundane": "", "": ""}
# Standard D&D coins in copper, used only to turn a fractional price ("0.5 gp") into a smaller coin.
COPPER = {"cp": 1, "sp": 10, "ep": 50, "gp": 100, "pp": 1000}
TRUE = {"yes", "y", "true", "t", "1", "x", "✓", "✔", "on", "required", "requires attunement"}
FALSE = {"no", "n", "false", "f", "0", "off", "-", "—", "none"}


class RowError(ValueError):
    pass


@dataclass
class MarketReport:
    currencies: list[dict] = field(default_factory=list)
    items: list[dict] = field(default_factory=list)
    shops: list[dict] = field(default_factory=list)
    stock: list[dict] = field(default_factory=list)
    loot_tables: list[dict] = field(default_factory=list)
    files: list[dict] = field(default_factory=list)
    skipped_files: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def counts(self) -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = {}
        for k in SECTIONS:
            c: dict[str, int] = defaultdict(int)
            for row in getattr(self, k):
                c[row["action"]] += 1
            out[k] = dict(c)
        return out

    def add(self, section: str, name: str, action: str, note: str = "", src: str = "", **extra) -> None:
        getattr(self, section).append({"name": name, "action": action, "note": note, "source": src, **extra})


# ---- values ------------------------------------------------------------------------------


def to_bool(v: str, what: str) -> bool | None:
    s = v.strip().lower()
    if not s:
        return None
    if s in TRUE or s.startswith("requires"):
        return True
    if s in FALSE:
        return False
    raise RowError(f"{what}: “{v}” isn't yes or no")


def to_int(v: str, what: str, lo: int, hi: int) -> int | None:
    s = v.strip().replace(",", "").replace("_", "").rstrip("%")
    if not s or s in ("-", "—"):
        return None
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise RowError(f"{what}: “{v}” isn't a number") from None
    if d != d.to_integral_value():
        raise RowError(f"{what}: “{v}” must be a whole number")
    n = int(d)
    if not lo <= n <= hi:
        raise RowError(f"{what}: {n:,} is outside {lo:,}–{hi:,}")
    return n


class Currencies:
    def __init__(self, db: Session, campaign_id: uuid.UUID):
        self.by_key: dict[str, Currency] = {}
        self.alias: dict[str, str] = {}
        for c in db.scalars(select(Currency).where(Currency.campaign_id == campaign_id)):
            self.learn(c)

    def learn(self, c: Currency) -> None:
        self.by_key[c.key] = c
        for a in (c.key, c.name.lower(), c.name.lower().rstrip("s")):
            self.alias.setdefault(a.strip().lower(), c.key)
        if c.key == GOLD:
            for a in ("gold", "gold pieces", "gold piece", "g"):
                self.alias.setdefault(a, GOLD)

    def key_of(self, currency_id: uuid.UUID | None) -> str:
        return next((c.key for c in self.by_key.values() if c.id == currency_id), GOLD)

    def key(self, text: str, *, for_price: bool = True) -> str:
        k = self.alias.get(text.strip().lower().rstrip("."))
        if k is None:
            raise RowError(f"Unknown currency “{text}”: add it on a currencies sheet or in campaign settings")
        if for_price and k in (XP, LEVELS):
            raise RowError(f"{self.by_key[k].name} can't be used as a price")
        return k

    def amount(self, text: str, default_currency: str, what: str) -> tuple[int, str] | None:
        """'25 gp', '1,500gp', '25' (+ the currency column), '0.5 gp' (-> 5 sp if there is a sp)."""
        s = text.strip()
        if not s or s in ("-", "—"):
            return None
        m = re.fullmatch(r"([0-9][0-9,_]*(?:\.[0-9]+)?|\.[0-9]+)\s*([^\d\s].*)?", s)
        if not m:
            raise RowError(f"{what}: can't read “{text}” (write it like 25 gp)")
        num = Decimal(m.group(1).replace(",", "").replace("_", ""))
        unit = (m.group(2) or default_currency or GOLD).strip()
        key = self.key(unit)
        if num == num.to_integral_value():
            n = int(num)
        else:
            n, key = self._smaller(num, key, text, what)
        if n > 100_000_000:
            raise RowError(f"{what}: {n:,} is too large")
        return n, key

    def _smaller(self, num: Decimal, key: str, text: str, what: str) -> tuple[int, str]:
        if key in COPPER:
            copper = num * COPPER[key]
            for coin in sorted(COPPER, key=COPPER.get, reverse=True):  # type: ignore[arg-type]
                if coin in self.by_key and COPPER[coin] < COPPER[key]:
                    q = copper / COPPER[coin]
                    if q == q.to_integral_value():
                        return int(q), coin
        raise RowError(f"{what}: “{text}” isn't a whole amount; use a smaller coin (add cp/sp currencies first)")


def _len(v: str, n: int, what: str) -> str:
    if len(v) > n:
        raise RowError(f"{what} is longer than {n} characters")
    return v


def _qty(row: dict) -> tuple[int, int, str]:
    """(min, max, note) from qty ('3', '1-6', '2d6') and/or min / max columns."""
    note = ""
    lo = hi = None
    q = row.get("qty", "").strip().lower().replace("–", "-").replace(" to ", "-").replace(" ", "")
    if q:
        if m := re.fullmatch(r"(\d+)d(\d+)", q):
            lo, hi = int(m.group(1)), int(m.group(1)) * int(m.group(2))
            note = f"{q} read as {lo}–{hi} (any value in between equally likely)"
        elif m := re.fullmatch(r"(\d+)-(\d+)", q):
            lo, hi = int(m.group(1)), int(m.group(2))
        else:
            lo = hi = to_int(q, "Quantity", 0, 1_000_000)
    if row.get("min"):
        lo = to_int(row["min"], "Min", 0, 1_000_000)
    if row.get("max"):
        hi = to_int(row["max"], "Max", 0, 1_000_000)
    lo = 1 if lo is None else lo
    hi = lo if hi is None else hi
    if hi < lo:
        raise RowError(f"Max ({hi}) is less than min ({lo})")
    if hi > 1_000_000:
        raise RowError("Quantity is too large")
    return lo, hi, note


# ---- the import ------------------------------------------------------------------------------


def run_market_import(db: Session, m: Membership, user: User, b: MarketBundle, on_existing: str) -> MarketReport:
    cid = m.campaign.id
    update = on_existing == "update"
    rep = MarketReport(files=list(b.files), skipped_files=list(b.skipped_files), warnings=list(b.warnings))
    ensure_system_currencies(db, cid)
    db.flush()
    curs = Currencies(db, cid)

    # ---- currencies ----
    seen: set[str] = set()
    for row in b.rows["currencies"]:
        src = row["_src"]
        key = re.sub(r"[^a-z0-9_]", "", (row.get("key") or row.get("name", "")).lower())[:20]
        name = (row.get("name") or row.get("key", "")).strip()[:60]
        if not key:
            rep.add("currencies", name or "?", "error", "No key (a short code like sp)", src)
            continue
        if row.get("auto") and (key in seen or key in curs.by_key):
            continue
        if key in seen:
            rep.add("currencies", key, "skip", "Listed twice in the file", src)
            continue
        seen.add(key)
        if key in curs.by_key:
            rep.add("currencies", key, "skip", "Already exists (currencies are never changed by an import)", src)
            continue
        if not m.is_admin:
            rep.add("currencies", key, "error", "Only campaign admins can add currencies", src)
            continue
        try:
            transferable = to_bool(row.get("transferable", ""), "Transferable")
        except RowError as e:
            rep.add("currencies", key, "error", str(e), src)
            continue
        c = Currency(campaign_id=cid, key=key, name=name or key, transferable=transferable is not False,
                     position=10 + len(curs.by_key))
        db.add(c)
        curs.learn(c)
        rep.add("currencies", key, "create", name, src)
    db.flush()

    # ---- items ----
    items: dict[str, Item] = {}
    for it in db.scalars(select(Item).where(Item.campaign_id == cid).order_by(Item.archived, Item.created_at)):
        items.setdefault(it.name.strip().lower(), it)
    done_items: set[str] = set()
    for row in b.rows["items"]:
        src = row["_src"]
        name = row.get("name", "").strip()
        k = name.lower()
        if not name:
            rep.add("items", "?", "error", "No name", src)
            continue
        if k in done_items:
            rep.add("items", name, "skip", "Listed twice in the file; the first row was used", src)
            continue
        done_items.add(k)
        existing = items.get(k)
        if existing is not None and not update:
            rep.add("items", name, "skip", "Already in the catalogue", src)
            continue
        try:
            vals, notes = _item_values(row, curs)
        except RowError as e:
            rep.add("items", name, "error", str(e), src)
            continue
        _len(name, 120, "Name")
        if existing is None:
            it = Item(campaign_id=cid, name=name, created_by_id=user.id, category=vals.pop("category", "gear"))
            for f, v in vals.items():
                setattr(it, f, v)
            if it.value_currency_id is None:
                it.value_currency_id = curs.by_key[GOLD].id
            db.add(it)
            items[k] = it
            rep.add("items", name, "create", "; ".join(notes), src)
        else:
            changed = [f for f, v in vals.items() if getattr(existing, f) != v]
            for f in changed:
                setattr(existing, f, vals[f])
            rep.add("items", name, "update" if changed else "skip",
                    "; ".join(notes + ([f"changes {', '.join(f.replace('_id', '') for f in changed)}"] if changed
                                      else ["Nothing to change"])), src)
    db.flush()

    # ---- shops ----
    shops: dict[str, Shop] = {}
    for s in db.scalars(select(Shop).where(Shop.campaign_id == cid).order_by(Shop.created_at)):
        shops.setdefault(s.name.strip().lower(), s)
    hubs: dict[str, Hub] = {}
    for h in db.scalars(select(Hub).where(Hub.campaign_id == cid)):
        hubs.setdefault(h.name.strip().lower(), h)
    done_shops: set[str] = set()
    for row in b.rows["shops"]:
        src = row["_src"]
        name = row.get("name", "").strip()
        k = name.lower()
        if not name:
            rep.add("shops", "?", "error", "No name", src)
            continue
        if k in done_shops:
            rep.add("shops", name, "skip", "Listed twice in the file; the first row was used", src)
            continue
        done_shops.add(k)
        existing = shops.get(k)
        if existing is not None and not update:
            rep.add("shops", name, "skip", "Already exists", src)
            continue
        notes: list[str] = []
        try:
            _len(name, 120, "Name")
            vals: dict = {}
            if row.get("keeper"):
                vals["keeper"] = _len(row["keeper"], 120, "Keeper")
            if row.get("description"):
                vals["description"] = _len(row["description"], 5000, "Description")
            for col, attr in (("visible", "visible"), ("open", "is_open"), ("buys_items", "buys_items")):
                v = to_bool(row.get(col, ""), col.replace("_", " ").capitalize())
                if v is not None:
                    vals[attr] = v
            rate = to_int(row.get("sell_rate", ""), "Sell rate", 0, 100)
            if rate is not None:
                vals["sell_rate"] = rate
            if row.get("hub"):
                hub = hubs.get(row["hub"].strip().lower())
                if hub is None:
                    notes.append(f"No hub called “{row['hub']}”, so it isn't placed in a town")
                else:
                    vals["hub_id"] = hub.id
        except RowError as e:
            rep.add("shops", name, "error", str(e), src)
            continue
        if existing is None:
            s = Shop(campaign_id=cid, name=name, **vals)
            db.add(s)
            shops[k] = s
            rep.add("shops", name, "create", "; ".join(notes), src)
        else:
            changed = [f for f, v in vals.items() if getattr(existing, f) != v]
            for f in changed:
                setattr(existing, f, vals[f])
            rep.add("shops", name, "update" if changed else "skip",
                    "; ".join(notes + ([f"changes {', '.join(changed)}"] if changed else ["Nothing to change"])), src)
    db.flush()

    # ---- stock ----
    lines: dict[tuple[uuid.UUID, uuid.UUID], ShopStock] = {}
    positions: dict[uuid.UUID, int] = defaultdict(int)
    if shops:
        for ln in db.scalars(select(ShopStock).where(ShopStock.shop_id.in_([s.id for s in shops.values()]))):
            lines[(ln.shop_id, ln.item_id)] = ln
            positions[ln.shop_id] = max(positions[ln.shop_id], ln.position + 1)
    done_lines: set[tuple] = set()
    for row in b.rows["stock"]:
        src = row["_src"]
        shop_name, item_name = row.get("shop", "").strip(), row.get("item", "").strip()
        label = f"{item_name or '?'} at {shop_name or '?'}"
        shop = shops.get(shop_name.lower())
        item = items.get(item_name.lower())
        if not shop_name or not item_name:
            rep.add("stock", label, "error", "Needs both a shop and an item", src)
            continue
        if shop is None:
            rep.add("stock", label, "error", f"No shop called “{shop_name}” (add it on the shops sheet)", src)
            continue
        if item is None:
            rep.add("stock", label, "error", f"No item called “{item_name}” in the catalogue or the items sheet", src)
            continue
        if (shop.id, item.id) in done_lines:
            rep.add("stock", label, "skip", "Listed twice in the file; the first row was used", src)
            continue
        done_lines.add((shop.id, item.id))
        try:
            price = curs.amount(row.get("price", ""), row.get("currency", ""), "Price")
            qty = to_int(row.get("stock", ""), "Stock", 0, 1_000_000)
        except RowError as e:
            rep.add("stock", label, "error", str(e), src)
            continue
        if price is None:
            price = (item.value, curs.key_of(item.value_currency_id))
        cur_id = curs.by_key[price[1]].id
        existing = lines.get((shop.id, item.id))
        if existing is None:
            db.add(ShopStock(shop_id=shop.id, item_id=item.id, price=price[0], currency_id=cur_id, stock=qty,
                             position=positions[shop.id]))
            positions[shop.id] += 1
            rep.add("stock", label, "create", f"{price[0]:,} {price[1]}" + (f", {qty} in stock" if qty is not None
                                                                         else ""), src)
        elif not update:
            rep.add("stock", label, "skip", "Already stocked", src)
        else:
            changed = existing.price != price[0] or existing.currency_id != cur_id or (
                row.get("stock", "").strip() != "" and existing.stock != qty)
            existing.price, existing.currency_id = price[0], cur_id
            if row.get("stock", "").strip():
                existing.stock = qty
            rep.add("stock", label, "update" if changed else "skip",
                    f"{price[0]:,} {price[1]}" if changed else "Nothing to change", src)
    db.flush()

    # ---- loot tables ----
    tables: dict[str, LootTable] = {}
    for t in db.scalars(select(LootTable).where(LootTable.campaign_id == cid).order_by(LootTable.created_at)):
        tables.setdefault(t.name.strip().lower(), t)
    meta: dict[str, dict] = {}
    order: list[str] = []
    for row in b.rows["loot_tables"]:
        k = row.get("name", "").strip().lower()
        if not k:
            rep.add("loot_tables", "?", "error", "No name", row["_src"])
            continue
        if k not in meta:
            meta[k] = row
            order.append(k)
    by_table: dict[str, list[dict]] = defaultdict(list)
    names: dict[str, str] = {k: meta[k]["name"].strip() for k in meta}
    for row in b.rows["loot"]:
        k = row.get("table", "").strip().lower()
        if not k:
            rep.warnings.append(f"{row['_src']}: loot line with no table name; left out")
            continue
        by_table[k].append(row)
        names.setdefault(k, row["table"].strip())
        if k not in order:
            order.append(k)
    for k in order:
        name = names[k]
        row = meta.get(k, {})
        src = row.get("_src") or by_table[k][0]["_src"]
        existing = tables.get(k)
        if existing is not None and not update:
            rep.add("loot_tables", name, "skip", "Already exists", src)
            continue
        try:
            _len(name, 120, "Name")
            rolls = to_int(row.get("rolls", ""), "Rolls", 0, 50)
            desc = _len(row.get("description", ""), 5000, "Description")
        except RowError as e:
            rep.add("loot_tables", name, "error", str(e), src)
            continue
        new_lines, problems = _loot_lines(by_table[k], items, curs)
        if len(new_lines) > 200:
            rep.add("loot_tables", name, "error", f"{len(new_lines)} lines; a table holds at most 200", src)
            continue
        notes = problems[:]
        if existing is None:
            t = LootTable(campaign_id=cid, name=name, description=desc, rolls=1 if rolls is None else rolls)
            db.add(t)
            db.flush()
            tables[k] = t
            action = "create"
        else:
            t = existing
            if rolls is not None:
                t.rolls = rolls
            if desc:
                t.description = desc
            action = "update"
        if by_table[k] or existing is None:
            if existing is not None:
                for old in db.scalars(select(LootEntry).where(LootEntry.table_id == t.id)):
                    db.delete(old)
                notes.insert(0, "lines replaced")
            for n, ln in enumerate(new_lines):
                db.add(LootEntry(table_id=t.id, position=n, **ln))
        rep.add("loot_tables", name, action, "; ".join(notes), src, lines=len(new_lines))
    db.flush()
    return rep


def _item_values(row: dict, curs: Currencies) -> tuple[dict, list[str]]:
    """Fields an item row fills in (blank cells left out) and notes for the report."""
    vals: dict = {}
    notes: list[str] = []
    if row.get("category"):
        vals["category"] = _len(row["category"].strip().lower(), 40, "Category")
    if row.get("rarity"):
        r = RARITIES.get(re.sub(r"[^a-z]", "", row["rarity"].lower()))
        if r is None and (m := re.match(r"\s*(very rare|uncommon|common|rare|legendary|artifact)\b",
                                        row["rarity"], re.IGNORECASE)):
            r = m.group(1).lower()  # "Uncommon (requires attunement)"
        if r is None:
            r = _len(row["rarity"].strip().lower(), 20, "Rarity")
            notes.append(f"rarity “{r}” isn't one of the usual ones")
        vals["rarity"] = r
    if row.get("description"):
        vals["description"] = _len(row["description"], 20_000, "Description")
    amt = curs.amount(row.get("value", ""), row.get("currency", ""), "Value")
    if amt is not None:
        vals["value"], vals["value_currency_id"] = amt[0], curs.by_key[amt[1]].id
        if amt[1] not in (row.get("currency", "").strip().lower(), *re.findall(r"[a-z]+", row["value"].lower())):
            notes.append(f"value stored as {amt[0]:,} {amt[1]}")
    elif row.get("currency"):
        vals["value_currency_id"] = curs.by_key[curs.key(row["currency"])].id
    for f, label in (("attunement", "Attunement"), ("consumable", "Consumable"), ("dm_only", "DM only")):
        v = to_bool(row.get(f, ""), label)
        if v is not None:
            vals[f] = v
    return vals, notes


def _loot_lines(rows: list[dict], items: dict[str, Item], curs: Currencies) -> tuple[list[dict], list[str]]:
    out: list[dict] = []
    problems: list[str] = []
    for row in rows:
        where = row["_src"]
        try:
            lo, hi, note = _qty(row)
            weight = to_int(row.get("weight", ""), "Weight", 0, 10_000)
            always = to_bool(row.get("always", ""), "Always") or False
            item_name = row.get("item", "").strip()
            cur_text = row.get("currency", "").strip()
            line: dict = {"min_qty": lo, "max_qty": hi, "weight": 1 if weight is None else weight, "always": always}
            if item_name and (it := items.get(item_name.lower())) is not None:
                line["item_id"] = it.id
            elif item_name and not cur_text and re.fullmatch(r"[\d,]+\s*\S+", item_name):
                amt = curs.amount(item_name, "", "Item")  # "50 gp" in the item column
                assert amt is not None
                line["currency_id"] = curs.by_key[amt[1]].id
                line["min_qty"], line["max_qty"] = lo * amt[0], hi * amt[0]
            elif item_name:
                raise RowError(f"no item called “{item_name}”")
            elif cur_text:
                line["currency_id"] = curs.by_key[curs.key(cur_text)].id
            else:
                raise RowError("needs an item or a currency")
            if note:
                problems.append(f"{where}: {note}")
            out.append(line)
        except RowError as e:
            problems.append(f"{where}: {e}; line left out")
    return out, problems
