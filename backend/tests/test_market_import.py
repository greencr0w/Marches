"""Bulk market import: CSV / Excel / JSON in, preview first, matched by name, export reads back."""
import io
import json
import zipfile

from app.modules.imports.market_parse import read_market_files
from tests.test_hubs import hub

ITEMS = """Name,Type,Rarity,Cost,Attunement,Description,Source book
Potion of Healing,Potion,Common,50 gp,,Regain 2d4+2 HP,SRD
Bag of Holding,Wondrous Item,Uncommon,500gp,no,Holds a lot,SRD
Candle,Gear,,1 cp,,,SRD
Ball bearings (bag of 1000),gear,,0.1 gp,,,
Broken thing,gear,,lots,,,
Potion of healing,potion,,,,,
"""

STOCK = """Shop;Item;Price;Stock
The Gilded Flagon;Potion of Healing;;3
The Gilded Flagon;Candle;2 cp;
The Gilded Flagon;Unicorn horn;100 gp;1
Nowhere;Candle;;
"""

SHOPS = """name,keeper,hub,sell rate,visible
The Gilded Flagon,Ada,Brindlemark,40,yes
"""

CURRENCIES = """key,name
cp,Copper
sp,Silver
"""

LOOT = """table,item,currency,qty,weight,always
Goblin pockets,,cp,2d6,,yes
Goblin pockets,Candle,,1-3,3,
Goblin pockets,15 sp,,,1,
Goblin pockets,Nonsense,,,1,
"""


def post(w, files, apply=False, who="admin", **form):
    return w[who].post(f"/api/campaigns/{w['cid']}/import/market",
                       files=[("files", (n, d)) for n, d in files],
                       data={"apply": str(apply).lower(), **form})


def bundle():
    return [("currencies.csv", CURRENCIES), ("items.csv", ITEMS), ("shops.csv", SHOPS), ("stock.csv", STOCK),
            ("loot.csv", LOOT)]


def test_preview_saves_nothing_then_import(world):
    hub(world)
    r = post(world, bundle())
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["applied"] is False
    assert rep["counts"]["items"] == {"create": 4, "error": 1, "skip": 1}
    assert world["dm"].get(f"/api/campaigns/{world['cid']}/items").json() == []
    assert any("Source book" in w for w in rep["warnings"])

    rep = post(world, bundle(), apply=True).json()
    assert rep["applied"] is True
    items = {i["name"]: i for i in world["dm"].get(f"/api/campaigns/{world['cid']}/items").json()}
    assert set(items) == {"Potion of Healing", "Bag of Holding", "Candle", "Ball bearings (bag of 1000)"}
    assert items["Bag of Holding"]["category"] == "wondrous item" and items["Bag of Holding"]["rarity"] == "uncommon"
    assert (items["Candle"]["value"], items["Candle"]["value_currency"]) == (1, "cp")
    # 0.1 gp has no whole gp value: it's stored as 1 sp, the biggest coin that makes it whole.
    assert (items["Ball bearings (bag of 1000)"]["value"], items["Ball bearings (bag of 1000)"]["value_currency"]) \
        == (1, "sp")
    assert items["Potion of Healing"]["consumable"] is False

    shops = world["dm"].get(f"/api/campaigns/{world['cid']}/shops").json()
    assert len(shops) == 1 and shops[0]["sell_rate"] == 40 and shops[0]["hub_id"]
    stock = {s["item"]["name"]: s for s in shops[0]["stock"]}
    assert (stock["Potion of Healing"]["price"], stock["Potion of Healing"]["currency"],
            stock["Potion of Healing"]["stock"]) == (50, "gp", 3)
    assert (stock["Candle"]["price"], stock["Candle"]["currency"], stock["Candle"]["stock"]) == (2, "cp", None)
    errs = [s for s in rep["stock"] if s["action"] == "error"]
    assert len(errs) == 2 and "Unicorn horn" in errs[0]["note"] and "Nowhere" in errs[1]["note"]

    tables = world["dm"].get(f"/api/campaigns/{world['cid']}/loot-tables").json()
    assert len(tables) == 1
    lines = tables[0]["lines"]
    assert [(ln["currency"], ln["item_name"], ln["min_qty"], ln["max_qty"], ln["always"]) for ln in lines] == [
        ("cp", None, 2, 12, True), (None, "Candle", 1, 3, False), ("sp", None, 15, 15, False)]
    assert "Nonsense" in rep["loot_tables"][0]["note"]


def test_rerun_skips_or_updates(world):
    post(world, bundle(), apply=True)
    again = post(world, bundle(), apply=True).json()
    assert again["counts"]["items"].get("create", 0) == 0
    assert again["counts"]["stock"].get("create", 0) == 0
    assert again["counts"]["loot_tables"] == {"skip": 1}

    changed = ITEMS.replace("50 gp,,Regain", "75 gp,,Regain")
    rep = post(world, [("items.csv", changed), ("stock.csv", "shop,item,price\nThe Gilded Flagon,Candle,3 cp\n"),
                       ("loot.csv", "table,item,qty\nGoblin pockets,Candle,5\n")],
               apply=True, on_existing="update").json()
    potion = next(r for r in rep["items"] if r["name"] == "Potion of Healing")
    assert potion["action"] == "update"
    assert next(r for r in rep["items"] if r["name"] == "Candle")["action"] == "skip"
    items = {i["name"]: i for i in world["dm"].get(f"/api/campaigns/{world['cid']}/items").json()}
    assert items["Potion of Healing"]["value"] == 75
    assert items["Potion of Healing"]["description"] == "Regain 2d4+2 HP"  # blank cells keep values
    shop = world["dm"].get(f"/api/campaigns/{world['cid']}/shops").json()[0]
    candle = next(s for s in shop["stock"] if s["item"]["name"] == "Candle")
    assert candle["price"] == 3
    potion_line = next(s for s in shop["stock"] if s["item"]["name"] == "Potion of Healing")
    assert potion_line["stock"] == 3  # not in this file: untouched
    table = world["dm"].get(f"/api/campaigns/{world['cid']}/loot-tables").json()[0]
    assert [(ln["item_name"], ln["min_qty"]) for ln in table["lines"]] == [("Candle", 5)]


def test_json_nested_and_round_trip(world):
    doc = {
        "items": [{"name": "Rope", "value": 1, "category": "gear"},
                  {"name": "Elixir", "value": "2.5 gp", "dm_only": True}],
        "shops": [{"name": "Chandler", "keeper": "Bo", "stock": [{"item": "Rope", "stock": 5}, "Elixir"]}],
        "loot_tables": [{"name": "Crate", "rolls": 2, "lines": ["Rope", {"currency": "gp", "qty": "1-10"}]}],
        "notes": "ignored",
    }
    rep = post(world, [("market.json", json.dumps(doc))], apply=True).json()
    assert rep["counts"]["items"] == {"create": 1, "error": 1}  # 2.5 gp with no sp currency yet
    assert any("notes" in w for w in rep["warnings"])
    assert rep["counts"]["stock"] == {"create": 1, "error": 1}

    r = world["dm"].get(f"/api/campaigns/{world['cid']}/market/export?format=json")
    assert r.status_code == 200
    exported = r.json()
    assert exported["shops"][0]["stock"] == [{"item": "Rope", "price": 1, "currency": "gp", "stock": 5}]
    assert exported["loot_tables"][0]["rolls"] == 2

    # The CSV export imports cleanly into a fresh campaign.
    z = world["dm"].get(f"/api/campaigns/{world['cid']}/market/export").content
    other = world["admin"].post("/api/campaigns", json={"name": "Elsewhere"}).json()
    r = world["admin"].post(f"/api/campaigns/{other['id']}/import/market", files=[("files", ("m.zip", z))],
                            data={"apply": "true"})
    assert r.status_code == 200, r.text
    assert r.json()["counts"]["items"] == {"create": 1}
    assert r.json()["counts"]["stock"] == {"create": 1}
    assert r.json()["counts"]["loot_tables"] == {"create": 1}


def test_templates_import_cleanly(world):
    hub(world, name="Saltmarsh")
    for fmt in ("csv", "json"):
        r = world["p1"].get(f"/api/import/market/template?format={fmt}")
        assert r.status_code == 200
        name = "t.zip" if fmt == "csv" else "t.json"
        rep = post(world, [(name, r.content)]).json()
        for section, counts in rep["counts"].items():
            assert "error" not in counts, (fmt, section, rep[section])
        assert rep["counts"]["items"] == {"create": 6}
        assert rep["counts"]["stock"] == {"create": 4}
        assert not [w for w in rep["warnings"]], rep["warnings"]
        assert all(not r["note"] or "lines" in r["note"] or "read as" in r["note"] for r in rep["loot_tables"])


def _xlsx(sheets: dict[str, list[list]]) -> bytes:
    """A minimal workbook, built by hand the way Excel lays one out (inline and shared strings)."""
    buf = io.BytesIO()
    shared: list[str] = []
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rns = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    with zipfile.ZipFile(buf, "w") as z:
        rels, entries = [], []
        for n, (name, rows) in enumerate(sheets.items(), start=1):
            xml_rows = []
            for ri, row in enumerate(rows, start=1):
                cells = []
                for ci, v in enumerate(row):
                    ref = f"{chr(65 + ci)}{ri}"
                    if v is None:
                        continue
                    if isinstance(v, bool):
                        cells.append(f'<c r="{ref}" t="b"><v>{int(v)}</v></c>')
                    elif isinstance(v, (int, float)):
                        cells.append(f'<c r="{ref}"><v>{v}</v></c>')
                    elif ci == 0:
                        shared.append(v)
                        cells.append(f'<c r="{ref}" t="s"><v>{len(shared) - 1}</v></c>')
                    else:
                        cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>')
                xml_rows.append(f'<row r="{ri}">{"".join(cells)}</row>')
            z.writestr(f"xl/worksheets/sheet{n}.xml", f'<worksheet {ns}><sheetData>{"".join(xml_rows)}</sheetData></worksheet>')
            rels.append(f'<Relationship Id="rId{n}" Target="worksheets/sheet{n}.xml" Type="ws"/>')
            entries.append(f'<sheet name="{name}" sheetId="{n}" r:id="rId{n}"/>')
        z.writestr("xl/workbook.xml", f'<workbook {ns} {rns}><sheets>{"".join(entries)}</sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   f'{"".join(rels)}</Relationships>')
        sst = "".join(f"<si><t>{s}</t></si>" for s in shared)
        z.writestr("xl/sharedStrings.xml", f"<sst {ns}>{sst}</sst>")
    return buf.getvalue()


def test_excel_workbook(world):
    data = _xlsx({
        "Magic Items": [["Item", "Rarity", "Price", "Attunement"], ["Wand of Sparks", "Rare", 4000, True],
                        ["Ring of Warmth", "very rare", 1500.0, False]],
        "Sheet2": [["Shop", "Item", "Price"], ["Bazaar", "Wand of Sparks", "4,500 gp"]],
        "Shops": [["Name", "Keeper"], ["Bazaar", "Zed"]],
    })
    b = read_market_files([("content.xlsx", data)])
    assert [f["kind"] for f in b.files] == ["items", "stock", "shops"]
    rep = post(world, [("content.xlsx", data)], apply=True).json()
    assert rep["counts"]["items"] == {"create": 2}
    items = {i["name"]: i for i in world["dm"].get(f"/api/campaigns/{world['cid']}/items").json()}
    assert items["Wand of Sparks"]["attunement"] is True and items["Wand of Sparks"]["value"] == 4000
    assert items["Ring of Warmth"]["rarity"] == "very rare"
    shop = world["dm"].get(f"/api/campaigns/{world['cid']}/shops").json()[0]
    assert shop["stock"][0]["price"] == 4500


def test_permissions_and_bad_files(world):
    assert post(world, bundle(), who="p1").status_code == 403
    # DMs can import, but adding currencies is an admin's job.
    rep = post(world, bundle(), who="dm").json()
    assert {r["action"] for r in rep["currencies"]} == {"error"}
    r = post(world, [("notes.txt", "hello\nworld\n")])
    assert r.status_code == 422
    r = post(world, [("bad.json", "{nope")])
    assert r.status_code == 422 and "isn't valid JSON" in r.json()["detail"]
    assert world["p1"].get(f"/api/campaigns/{world['cid']}/market/export").status_code == 403


def test_character_forge_bundle(world):
    """Green's Character Forge (Ember) homebrew bundles and data files import as they are."""
    bundle = {
        "_bundle": {"format": "character-forge-homebrew", "version": 1},
        "items": [
            {"id": "torch", "name": "Torch", "category": "Adventuring Gear", "cost_text": "1 cp", "cost_gp": 0.01},
            {"id": "lute", "name": "Lute", "category": "Tools", "cost_text": "", "cost_gp": 35.0},
            {"id": "bead", "name": "Glass Bead", "category": "Trade Goods", "cost_text": "0.5 gp"},
        ],
        "magic_items": [
            {"id": "w", "name": "Wand of Sparks", "item_type": "Wand, uncommon",
             "rarity": "uncommon (does not require attunement)", "requires_attunement": False},
            {"id": "a", "name": "Amulet of Health", "item_type": "Wondrous item", "rarity": "Rare",
             "requires_attunement": True, "description": "Con 19."},
            {"id": "p", "name": "Potion of Fire Breath", "item_type": "Potion", "rarity": "uncommon",
             "requires_attunement": False, "is_consumable": True},
        ],
        "weapons": [{"id": "bf", "name": "Bellow Flute", "category": "Martial", "damage_dice": "1d6",
                     "damage_type": "Bludgeoning", "properties_text": "Finesse"}],
        "armor": [{"id": "bk", "name": "Buckler", "category": "Shield", "base_ac": 1}],
        "spells": [{"id": "x", "name": "Not market content"}],
    }
    rep = post(world, [("obojima.json", json.dumps(bundle))], apply=True).json()
    assert rep["counts"]["items"] == {"create": 8}, rep["items"]
    assert [r["name"] for r in rep["currencies"]] == ["sp", "cp"]
    assert not rep["warnings"]
    items = {i["name"]: i for i in world["dm"].get(f"/api/campaigns/{world['cid']}/items").json()}
    assert (items["Torch"]["value"], items["Torch"]["value_currency"], items["Torch"]["category"]) == (1, "cp", "gear")
    assert (items["Lute"]["value"], items["Lute"]["category"]) == (35, "tool")
    assert (items["Glass Bead"]["value"], items["Glass Bead"]["value_currency"]) == (5, "sp")
    assert (items["Wand of Sparks"]["category"], items["Wand of Sparks"]["rarity"]) == ("wand", "uncommon")
    assert items["Amulet of Health"]["attunement"] is True and items["Amulet of Health"]["category"] == "wondrous"
    assert items["Potion of Fire Breath"]["consumable"] is True
    # Magic items: priced by rarity (2024 DMG, consumables half) and hidden from players until found.
    assert [(items[n]["value"], items[n]["dm_only"]) for n in ("Wand of Sparks", "Amulet of Health",
                                                                 "Potion of Fire Breath")] == [
        (400, True), (4000, True), (200, True)]
    assert items["Torch"]["dm_only"] is False
    assert "Amulet of Health" not in {i["name"] for i in world["p1"].get(f"/api/campaigns/{world['cid']}/items").json()}
    assert items["Bellow Flute"]["description"] == "Martial weapon; 1d6 bludgeoning; Finesse"
    assert items["Buckler"]["description"] == "Shield, AC +1"
    # Its data files are {"items": [...]} / {"magic_items": [...]} on their own.
    again = post(world, [("magic_items.json", json.dumps({"magic_items": bundle["magic_items"]}))]).json()
    assert again["counts"]["items"] == {"skip": 3}
