"""Read market content (currencies, items, shops, shop stock, loot tables) from CSV, Excel or JSON.

Every input ends up as the same thing: plain rows (dicts of our field name -> text) per kind, so
the import itself has one code path whatever the file was. Column names are matched loosely (case,
spaces and punctuation ignored, common synonyms accepted) and each sheet or file is recognised by its
name first and its columns second. The format is described for people in docs/market-import.md.
"""
import io
import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from xml.etree import ElementTree

from app.modules.imports.parse import ImportError_, _decode, _norm, _read_csv, _unquote

KINDS = ("currencies", "items", "shops", "stock", "loot_tables", "loot")
MAX_ROWS = 20_000  # per kind, per upload
MAX_TOTAL_BYTES = 60 * 1024 * 1024  # uncompressed, across every file and sheet
MAX_FILE_BYTES = 20 * 1024 * 1024

# Our field -> accepted header spellings (normalised: lower case, letters and digits only).
FIELDS: dict[str, dict[str, tuple[str, ...]]] = {
    "currencies": {
        "key": ("key", "code", "abbreviation", "abbr", "symbol", "short"),
        "name": ("name", "currency", "currencyname"),
        "transferable": ("transferable", "tradable", "tradeable", "canbetraded", "movable"),
        "auto": ("auto",),  # added by a converter, not the person: no report row if it already exists
    },
    "items": {
        "name": ("name", "item", "itemname", "title"),
        "category": ("category", "type", "itemtype", "kind", "group"),
        "rarity": ("rarity",),
        "value": ("value", "price", "cost", "baseprice", "listprice", "worth"),
        "currency": ("currency", "valuecurrency", "unit", "coin", "denomination"),
        "description": ("description", "desc", "text", "details", "notes", "effect"),
        "attunement": ("attunement", "attune", "requiresattunement", "attuned"),
        "consumable": ("consumable", "consumed", "singleuse", "usedup"),
        "dm_only": ("dmonly", "gmonly", "hidden", "secret", "dm", "private"),
    },
    "shops": {
        "name": ("name", "shop", "shopname", "store", "merchant"),
        "keeper": ("keeper", "shopkeeper", "owner", "proprietor", "npc"),
        "description": ("description", "desc", "details", "notes"),
        "hub": ("hub", "town", "hubtown", "location", "city", "settlement"),
        "visible": ("visible", "shown", "public"),
        "open": ("open", "isopen"),
        "buys_items": ("buysitems", "buys", "buysfromplayers"),
        "sell_rate": ("sellrate", "buyrate", "buyback", "buybackrate", "buybackpercent", "sellpercent"),
    },
    "stock": {
        "shop": ("shop", "shopname", "store", "merchant"),
        "item": ("item", "itemname", "name"),
        "price": ("price", "cost", "value"),
        "currency": ("currency", "unit", "coin", "denomination"),
        "stock": ("stock", "quantity", "qty", "available", "count", "onhand"),
    },
    "loot_tables": {
        "name": ("name", "table", "tablename", "loottable"),
        "description": ("description", "desc", "notes"),
        "rolls": ("rolls", "picks", "draws"),
    },
    "loot": {
        "table": ("table", "tablename", "loottable"),
        "item": ("item", "itemname"),
        "currency": ("currency", "coin", "coins", "unit"),
        "qty": ("qty", "quantity", "amount", "count"),
        "min": ("min", "minqty", "minquantity", "from", "low"),
        "max": ("max", "maxqty", "maxquantity", "to", "high"),
        "weight": ("weight", "chance", "odds", "w"),
        "always": ("always", "guaranteed", "fixed"),
    },
}

# Sheet / file names (normalised) for each kind. Checked as exact names first, then as substrings.
NAMES: dict[str, tuple[str, ...]] = {
    "currencies": ("currencies", "currency", "coins"),
    "loot_tables": ("loottables", "loottable", "tables"),
    "loot": ("loot", "lootentries", "lootlines", "lootrows", "treasure"),
    "stock": ("stock", "shopstock", "wares", "shopitems", "shopinventory"),
    "shops": ("shops", "shop", "stores", "merchants"),
    "items": ("items", "item", "catalogue", "catalog", "equipment", "gear", "magicitems"),
}


@dataclass
class MarketBundle:
    rows: dict[str, list[dict]] = field(default_factory=lambda: {k: [] for k in KINDS})
    files: list[dict] = field(default_factory=list)  # {"file", "kind", "rows"}
    skipped_files: list[dict] = field(default_factory=list)  # {"file", "reason"}
    warnings: list[str] = field(default_factory=list)

    def empty(self) -> bool:
        return not any(self.rows.values())


def _columns(kind: str, headers: list[str]) -> dict[str, str]:
    """{our field: their header}. Unknown headers are reported by the caller."""
    by_norm: dict[str, str] = {}
    for h in headers:
        by_norm.setdefault(_norm(h), h)
    out: dict[str, str] = {}
    for f, aliases in FIELDS[kind].items():
        for a in aliases:
            if a in by_norm and by_norm[a] not in out.values():
                out[f] = by_norm[a]
                break
    return out


def kind_of(name: str, headers: list[str]) -> str | None:
    n = _norm(PurePosixPath(name).stem)
    hs = {_norm(h) for h in headers}

    def has(kind: str, f: str) -> bool:
        return any(a in hs for a in FIELDS[kind][f])

    # Columns that can only mean one thing win over the name.
    if has("loot", "table") and (has("loot", "item") or has("loot", "weight") or has("loot", "qty")):
        return "loot"
    if any(a in hs for a in ("shop", "shopname", "store")) and any(a in hs for a in ("item", "itemname")):
        return "stock"
    for kind, names in NAMES.items():
        if n in names:
            return _loot_split(kind, hs)
    for kind, names in NAMES.items():
        if any(w in n for w in names):
            return _loot_split(kind, hs)
    # Unnamed (Sheet1, export.csv...): go by the columns.
    if has("shops", "keeper") or has("shops", "sell_rate"):
        return "shops"
    if has("items", "name") and (has("items", "value") or has("items", "rarity") or has("items", "category")):
        return "items"
    if "key" in hs and hs <= {"key", "name", "transferable", "code", "currency", "abbreviation", "abbr"}:
        return "currencies"
    return None


def _loot_split(kind: str, hs: set[str]) -> str:
    """A 'loot tables' sheet that has item / weight columns holds lines, not table settings."""
    if kind == "loot_tables" and any(a in hs for f in ("item", "weight", "qty", "currency")
                                     for a in FIELDS["loot"][f]):
        return "loot"
    return kind


def add_table(b: MarketBundle, source: str, headers: list[str], raw: list[dict[str, str]],
              kind: str | None = None) -> None:
    headers = [h for h in headers if h and h.strip()]
    kind = kind or kind_of(source, headers)
    if kind is None:
        if raw:
            b.skipped_files.append({"file": source, "reason": "Couldn't tell what this holds: name the file or "
                                    "sheet items, shops, stock, loot_tables, loot or currencies"})
        return
    cols = _columns(kind, headers)
    unused = [h for h in headers if h not in cols.values()]
    if unused:
        b.warnings.append(f"{source}: column(s) not used: {', '.join(unused[:12])}")
    count = 0
    for n, r in enumerate(raw, start=2):  # row 1 is the header
        row = {f: _unquote(str(r.get(h) or "").strip()) for f, h in cols.items()}
        if not any(row.values()):
            continue
        row["_src"] = f"{source} row {n}"
        b.rows[kind].append(row)
        count += 1
        if len(b.rows[kind]) > MAX_ROWS:
            raise ImportError_(f"More than {MAX_ROWS:,} {kind.replace('_', ' ')} rows: split the upload")
    b.files.append({"file": source, "kind": kind, "rows": count})


# ---- JSON -----------------------------------------------------------------------------


def _text(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, (list, tuple)):
        return ", ".join(_text(x) for x in v)
    if isinstance(v, dict):
        return json.dumps(v)
    return str(v)


def parse_json(source: str, text: str, b: MarketBundle) -> None:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ImportError_(f"{source} isn't valid JSON (line {e.lineno}, column {e.colno}: {e.msg})") from None
    if isinstance(data, list):  # a bare list of items
        data = {"items": data}
    if not isinstance(data, dict):
        raise ImportError_(f"{source}: expected an object with items, shops, loot_tables… lists")
    if is_character_forge(data):
        data = from_character_forge(data)
    aliases = {_norm(k): k for k in data}
    nested_stock: list[dict] = []
    nested_lines: list[dict] = []
    for kind in KINDS:
        key = next((aliases[n] for n in (_norm(kind), *NAMES[kind]) if n in aliases), None)
        if key is None:
            continue
        rows = data[key]
        if not isinstance(rows, list):
            b.warnings.append(f"{source}: “{key}” should be a list; ignored")
            continue
        flat: list[dict[str, str]] = []
        headers: list[str] = []
        for i, obj in enumerate(rows):
            if isinstance(obj, str) and kind in ("items", "shops", "loot_tables", "currencies"):
                obj = {"name": obj} if kind != "currencies" else {"key": obj, "name": obj}
            if not isinstance(obj, dict):
                b.warnings.append(f"{source}: {key}[{i}] isn't an object; ignored")
                continue
            if kind == "shops":
                for s in _list(obj.pop("stock", None) or obj.pop("items", None) or obj.pop("wares", None)):
                    nested_stock.append({**({"item": s} if isinstance(s, str) else s), "shop": obj.get("name")})
            if kind == "loot_tables":
                for ln in _list(obj.pop("lines", None) or obj.pop("entries", None) or obj.pop("loot", None)):
                    nested_lines.append({**({"item": ln} if isinstance(ln, str) else ln), "table": obj.get("name")})
            row = {k: _text(v) for k, v in obj.items()}
            flat.append(row)
            headers += [k for k in row if k not in headers]
        add_table(b, f"{source} › {key}", headers, flat, kind)
    for kind, extra, label in (("stock", nested_stock, "shop stock"), ("loot", nested_lines, "loot lines")):
        extra = [e for e in extra if isinstance(e, dict)]
        if extra:
            headers = list(dict.fromkeys(k for e in extra for k in e))
            add_table(b, f"{source} › {label}", headers, [{k: _text(v) for k, v in e.items()} for e in extra], kind)
    unknown = [k for k in data if not any(_norm(k) in (_norm(kind), *NAMES[kind]) for kind in KINDS)]
    if unknown:
        b.warnings.append(f"{source}: section(s) not used: {', '.join(unknown[:12])}")


# ---- Character Forge (Ember) homebrew bundles and data files ----------------------------------
# Its items carry cost_text ("15 gp") and a category; magic_items carry item_type, rarity and
# requires_attunement but no price; weapons and armor have stats but no price. See its
# HOMEBREW_FORMAT.md. Everything else in a bundle (races, spells…) isn't market content.

CF_SECTIONS = ("magic_items", "weapons", "armor")
CF_CATEGORY = {
    "adventuring gear": "gear", "trade goods": "trade good", "tools": "tool", "tool": "tool",
    "poisons": "poison", "drugs": "drug", "mounts and vehicles": "mount or vehicle", "armor": "armour",
    "shield": "armour", "wondrous item": "wondrous", "wondrous": "wondrous",
}
# Magic items have no price in Character Forge: use the 2024 DMG's price by rarity (consumables half).
CF_PRICE = {"common": 100, "uncommon": 400, "rare": 4000, "very rare": 40000, "legendary": 200000}
CF_COINS = (("pp", "Platinum"), ("ep", "Electrum"), ("sp", "Silver"), ("cp", "Copper"))
CF_RARITY = re.compile(r"\b(very rare|uncommon|common|rare|legendary|artifact)\b", re.IGNORECASE)
CF_IGNORED = {"_bundle", "_manifest", "bundles", "races", "classes", "subclasses", "backgrounds", "spells", "feats",
              "conditions", "deities", "vehicles", "invocations", "rewards", "beasts", "mounts", "monsters",
              "bastion_facilities", "choice_options", "divine_remnants", "source_names"}


def is_character_forge(data: dict) -> bool:
    if isinstance(data.get("_bundle"), dict) or any(k in data for k in CF_SECTIONS):
        return True
    items = data.get("items")
    return isinstance(items, list) and any(isinstance(i, dict) and ("cost_text" in i or "cost_gp" in i)
                                           for i in items[:20])


def _cf_category(text: str) -> str:
    t = (text or "").strip().lower()
    base = re.split(r" \(|,", t)[0].strip()
    if base.startswith("weapon"):
        return "weapon"
    return CF_CATEGORY.get(t) or CF_CATEGORY.get(base) or base or "gear"


def _cf_rarity(text: str) -> str:
    m = CF_RARITY.search(text or "")
    return m.group(1).lower() if m else ""


def from_character_forge(data: dict) -> dict:
    """A Character Forge bundle or data file -> our JSON shape (items only)."""
    out: list[dict] = []
    for i in _list(data.get("items")):
        if not isinstance(i, dict):
            continue
        cost = str(i.get("cost_text") or "").strip()
        if not re.search(r"\d", cost) and isinstance(i.get("cost_gp"), (int, float)) and i["cost_gp"]:
            cost = f"{i['cost_gp']} gp"
        out.append({"name": i.get("name"), "category": _cf_category(str(i.get("category") or "")),
                    "value": cost if re.search(r"\d", cost) else "", "description": i.get("description") or ""})
    for i in _list(data.get("magic_items")):
        if not isinstance(i, dict):
            continue
        rarity = _cf_rarity(str(i.get("rarity") or ""))
        price = CF_PRICE.get(rarity)
        if price and i.get("is_consumable"):
            price //= 2
        # Unfound treasure: hidden from players' catalogue until a character holds one.
        out.append({"name": i.get("name"), "category": _cf_category(str(i.get("item_type") or "wondrous")),
                    "rarity": rarity, "value": f"{price} gp" if price else "", "dm_only": True,
                    "attunement": bool(i.get("requires_attunement")), "consumable": bool(i.get("is_consumable")),
                    "description": i.get("description") or ""})
    for w in _list(data.get("weapons")):
        if isinstance(w, dict):
            dmg = " ".join(x for x in (str(w.get("damage_dice") or ""), str(w.get("damage_type") or "").lower()) if x)
            desc = "; ".join(x for x in (f"{w.get('category', '')} weapon".strip(), dmg, w.get("properties_text") or "")
                             if x and x != "weapon")
            out.append({"name": w.get("name"), "category": "weapon", "description": desc})
    for a in _list(data.get("armor")):
        if isinstance(a, dict):
            kind = str(a.get("category") or "")
            ac = a.get("base_ac")
            desc = f"{kind} armour" if kind.lower() != "shield" else "Shield"
            if ac:
                desc += f", AC {'+' if kind.lower() == 'shield' else ''}{ac}"
            if a.get("stealth_disadvantage"):
                desc += ", disadvantage on Stealth"
            out.append({"name": a.get("name"), "category": "armour", "description": desc})
    rest = {k: v for k, v in data.items() if k not in ("items", *CF_SECTIONS) and k not in CF_IGNORED}
    # Prices in copper or silver need those coins; add the standard ones the file uses (shown in the preview).
    used = {m.lower() for i in out for m in re.findall(r"\d\s*(cp|sp|ep|pp)\b", str(i.get("value", "")), re.IGNORECASE)}
    if any(re.match(r"\s*\d*\.\d*[1-9]", str(i.get("value", ""))) for i in out):
        used |= {"sp", "cp"}  # "0.5 gp" is stored as 5 sp
    coins = [{"key": k, "name": n, "_auto": True} for k, n in CF_COINS if k in used]
    return {**rest, "currencies": [*_list(rest.get("currencies")), *coins], "items": out}


def _list(v: object) -> list:
    return v if isinstance(v, list) else []


# ---- Excel (.xlsx) ------------------------------------------------------------------------
# A small reader so spreadsheets can be uploaded as they are, without a library: an .xlsx file is a zip
# of XML parts. Only cell values are read (no formulas are evaluated; the value Excel saved is used).

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _col_index(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):  # type: ignore[union-attr]
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_xlsx(source: str, data: bytes, b: MarketBundle) -> None:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ImportError_(f"{source} isn't a readable Excel file (save it as .xlsx or CSV)") from None
    if sum(i.file_size for i in z.infolist()) > MAX_TOTAL_BYTES:
        raise ImportError_(f"{source} is too large once unpacked")

    def part(name: str) -> ElementTree.Element | None:
        try:
            return ElementTree.fromstring(z.read(name))
        except KeyError:
            return None

    wb = part("xl/workbook.xml")
    rels = part("xl/_rels/workbook.xml.rels")
    if wb is None or rels is None:
        raise ImportError_(f"{source} isn't an .xlsx workbook (old .xls files: save as .xlsx or CSV)")
    targets = {r.get("Id"): r.get("Target", "") for r in rels}
    shared: list[str] = []
    sst = part("xl/sharedStrings.xml")
    if sst is not None:
        for si in sst.findall("m:si", _NS):
            shared.append("".join(t.text or "" for t in si.iter(f"{{{_NS['m']}}}t")))
    for sheet in wb.findall("m:sheets/m:sheet", _NS):
        name = sheet.get("name", "Sheet")
        target = targets.get(sheet.get(_REL), "")
        path = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
        root = part(path)
        if root is None:
            continue
        grid: list[list[str]] = []
        for row in root.iterfind("m:sheetData/m:row", _NS):
            cells: list[str] = []
            for c in row.findall("m:c", _NS):
                ref = c.get("r")
                idx = _col_index(ref) if ref else len(cells)
                if idx > 200:
                    continue
                t = c.get("t", "n")
                v = c.find("m:v", _NS)
                if t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(f"{{{_NS['m']}}}t"))
                elif v is None or v.text is None:
                    val = ""
                elif t == "s":
                    val = shared[int(v.text)] if v.text.isdigit() and int(v.text) < len(shared) else ""
                elif t == "b":
                    val = "yes" if v.text == "1" else "no"
                elif t == "n":
                    val = _number(v.text)
                else:
                    val = v.text
                cells += [""] * (idx - len(cells) + 1) if idx >= len(cells) else []
                cells[idx] = val
            grid.append(cells)
        grid = [r for r in grid if any(x.strip() for x in r)]
        if not grid:
            continue
        headers = [h.strip() for h in grid[0]]
        raw = [{h: (r[i] if i < len(r) else "") for i, h in enumerate(headers) if h} for r in grid[1:]]
        add_table(b, f"{PurePosixPath(source).name} › {name}", headers, raw)


def _number(s: str) -> str:
    try:
        f = float(s)
    except ValueError:
        return s
    return str(int(f)) if f.is_integer() else repr(round(f, 6))


# ---- entry point --------------------------------------------------------------------------


def _add(path: str, data: bytes, b: MarketBundle) -> None:
    low = path.lower()
    name = PurePosixPath(path).name
    if name.startswith((".", "~$")) or "__macosx" in low:
        return
    if len(data) > MAX_FILE_BYTES:
        b.skipped_files.append({"file": path, "reason": "Larger than 20 MB: split it"})
    elif low.endswith((".csv", ".tsv", ".txt")):
        headers, raw = _read_csv(_decode(data))
        add_table(b, path, headers, raw)
    elif low.endswith(".json"):
        parse_json(path, _decode(data), b)
    elif low.endswith(".xlsx"):
        read_xlsx(path, data, b)
    elif low.endswith((".xls", ".ods", ".numbers")):
        b.skipped_files.append({"file": path, "reason": "Save it as .xlsx or CSV first"})
    else:
        b.skipped_files.append({"file": path, "reason": "Not a CSV, Excel (.xlsx) or JSON file"})


def read_market_files(files: list[tuple[str, bytes]]) -> MarketBundle:
    """files: (name, bytes) as uploaded. Zips are opened one level deep."""
    b = MarketBundle()
    total = 0
    for name, data in files:
        if name.lower().endswith(".zip"):
            try:
                z = zipfile.ZipFile(io.BytesIO(data))
            except zipfile.BadZipFile:
                raise ImportError_(f"{name} isn't a readable zip file") from None
            for info in z.infolist():
                if info.is_dir():
                    continue
                total += info.file_size
                if total > MAX_TOTAL_BYTES:
                    raise ImportError_("Too much to import in one go (60 MB unpacked): split it")
                _add(info.filename, z.read(info), b)
        else:
            total += len(data)
            if total > MAX_TOTAL_BYTES:
                raise ImportError_("Too much to import in one go (60 MB): split it")
            _add(name, data, b)
    return b
