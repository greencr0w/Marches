import io
import zipfile

from app.modules.imports.parse import read_files, split_list, to_datetime

CHARACTERS = """Character Name,Player,Class,Race,Level,XP,Gold,Status,D&D Beyond
Brakka Stonefist,player1,Fighter 5,Dwarf,5,6500,120,Active,https://www.dndbeyond.com/characters/1
Wren,Somebody Else,Rogue 3,Halfling,3,,40,Retired,
Old Tom,player2,Wizard 2,Human,2,300,5,Dead,
"""

ADVENTURES = """Title;Date;GM;Players;Summary;Tags
The Drowned Chapel;2025-03-04 19:30;dungeonmaster;Brakka Stonefist, Old Tom;Into the flooded crypt.;dungeon, horror
Beacon on Greyspine;2099-01-01;Nobody;Brakka Stonefist;Future trip;
"""

REWARDS = """Character,XP,Gold,Reason,Adventure,Date
Brakka Stonefist,500,20,Chapel loot,The Drowned Chapel,2025-03-05
Ghost,100,,Not a character,,
"""

PAGE_PUBLIC = """---
title: Saltfens
type: place
visibility: public
climate: wet
---
# Saltfens

The fens hide [[The Drowned Chapel Ruins]] and [[@Brakka Stonefist]].

## GM Notes
The cult meets here.
"""

PAGE_SECRET = """---
gm_only: true
---
# The Drowned Chapel Ruins

Only the DM knows.
"""


def export_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("export/characters.csv", CHARACTERS)
        z.writestr("export/adventures.csv", ADVENTURES)
        z.writestr("export/rewards.csv", REWARDS)
        z.writestr("export/wiki/Places/Saltfens.md", PAGE_PUBLIC)
        z.writestr("export/wiki/Lore/The Drowned Chapel Ruins.md", PAGE_SECRET)
        z.writestr("export/wiki/Lore/Untagged.md", "Just text with no markers.")
        z.writestr("export/inventories.csv", "Character,Item\nBrakka Stonefist,Rope\n")
        z.writestr("export/__MACOSX/._junk", "x")
    return buf.getvalue()


def post(w, data: bytes, apply: bool, name="export.zip", **form):
    return w["admin"].post(
        f"/api/campaigns/{w['cid']}/import/westmarches",
        files=[("files", (name, data, "application/zip"))],
        data={"apply": "true" if apply else "false", **form},
    )


def test_parser_reads_the_export():
    b = read_files([("export.zip", export_zip())])
    assert [c.name for c in b.characters] == ["Brakka Stonefist", "Wren", "Old Tom"]
    brakka = b.characters[0]
    assert (brakka.level, brakka.xp, brakka.gold, brakka.char_class, brakka.ancestry) == (5, 6500, 120, "Fighter 5", "Dwarf")
    assert b.adventures[0].party == ["Brakka Stonefist", "Old Tom"]  # ";"-separated file, ","-separated tags
    assert b.adventures[0].tags == ["dungeon", "horror"]
    assert b.rewards[0].amounts == {"xp": 500, "gold": 20}
    pages = {p.title: p for p in b.pages}
    assert pages["Saltfens"].visibility == "players" and pages["Saltfens"].page_type == "place"
    assert pages["Saltfens"].dm_notes == "The cult meets here." and "GM Notes" not in pages["Saltfens"].body
    assert pages["Saltfens"].attributes == {"Climate": "wet"}
    assert pages["The Drowned Chapel Ruins"].visibility == "dm" and pages["The Drowned Chapel Ruins"].category == "Lore"
    assert pages["Untagged"].visibility is None
    assert [f["file"] for f in b.skipped_files] == ["export/inventories.csv"]


def test_value_helpers():
    assert split_list("Brakka (Sam), Wren") == ["Brakka", "Wren"]
    assert split_list("A; B, Jr.") == ["A", "B, Jr."]
    assert to_datetime("2025-03-04").year == 2025
    assert to_datetime("4 March 2025").month == 3
    assert to_datetime("03/04/2025") is None  # ambiguous


def test_preview_saves_nothing_then_import(world):
    w = world
    r = post(w, export_zip(), apply=False)
    assert r.status_code == 200, r.text
    preview = r.json()
    assert preview["applied"] is False
    assert preview["counts"]["characters"] == {"create": 3}
    assert w["admin"].get(f"/api/campaigns/{w['cid']}/characters").json() == []
    assert w["admin"].get(f"/api/campaigns/{w['cid']}/wiki").json() == []

    r = post(w, export_zip(), apply=True)
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["counts"] == preview["counts"]
    assert rep["counts"]["rewards"] == {"create": 1, "skip": 1}
    assert rep["counts"]["pages"] == {"create": 3}

    chars = {c["name"]: c for c in w["admin"].get(f"/api/campaigns/{w['cid']}/characters").json()}
    assert set(chars) >= {"Brakka Stonefist", "Wren", "Old Tom"}
    brakka = w["admin"].get(f"/api/characters/{chars['Brakka Stonefist']['id']}").json()
    assert brakka["owner_id"] == w["p1"].user["id"] and brakka["status"] == "active" and brakka["level"] == 5
    assert brakka["xp"] == 6500  # 6000 starting + 500 from the imported reward log
    wren = w["admin"].get(f"/api/characters/{chars['Wren']['id']}").json()
    assert wren["owner_id"] is None and wren["status"] == "retired" and wren["level"] == 3
    assert chars["Old Tom"]["status"] == "deceased"

    advs = {a["title"]: a for a in w["dm"].get(f"/api/campaigns/{w['cid']}/adventures?when=all").json()}
    chapel = w["dm"].get(f"/api/adventures/{advs['The Drowned Chapel']['id']}").json()
    assert chapel["status"] == "completed" and chapel["dm_id"] == w["dm"].user["id"]
    assert sorted(s["character_name"] for s in chapel["signups"]) == ["Brakka Stonefist", "Old Tom"]
    assert advs["Beacon on Greyspine"]["status"] == "draft"  # future: left for the DM to publish
    assert advs["Beacon on Greyspine"]["dm_id"] == w["admin"].user["id"]

    pages = {p["title"]: p for p in w["admin"].get(f"/api/campaigns/{w['cid']}/wiki").json()}
    salt = w["admin"].get(f"/api/wiki/{pages['Saltfens']['id']}").json()
    assert salt["visibility"] == "players" and salt["dm_notes"] == "The cult meets here."
    # Links resolved even though the linked page came later in the export
    assert f"[[page:{pages['The Drowned Chapel Ruins']['id']}]]" in salt["body"]
    assert f"[[character:{chars['Brakka Stonefist']['id']}]]" in salt["body"]
    assert pages["Untagged"]["visibility"] == "dm"  # no marker: DMs-only by default
    # Players see only the public page
    assert [p["title"] for p in w["p1"].get(f"/api/campaigns/{w['cid']}/wiki").json()] == ["Saltfens"]

    # Running it again changes nothing
    again = post(w, export_zip(), apply=True).json()["counts"]
    assert again["characters"] == {"skip": 3} and again["pages"] == {"skip": 3}
    assert again["adventures"] == {"skip": 2} and again["rewards"] == {"skip": 2}


def test_loose_files_and_permissions(world):
    w = world
    r = w["dm"].post(f"/api/campaigns/{w['cid']}/import/westmarches",
                     files=[("files", ("characters.csv", CHARACTERS.encode(), "text/csv"))])
    assert r.status_code == 403
    r = post(w, b"Name,Notes\n", apply=False, name="random.csv")
    assert r.status_code == 422
    r = post(w, PAGE_SECRET.encode(), apply=True, name="Secret.md", visibility="players")
    assert r.status_code == 200 and r.json()["pages"][0]["visibility"] == "dm"  # the file's own marker wins
    r = post(w, b"not a zip", apply=False, name="export.zip")
    assert r.status_code == 422
