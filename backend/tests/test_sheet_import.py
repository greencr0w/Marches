import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from app.core.config import get_settings
from app.integrations.sheets import SheetImportError
from app.integrations.sheets import dndbeyond as ddb_mod
from app.integrations.sheets.dndbeyond import DndBeyond
from app.modules.characters import sheets as sheets_mod

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "ddb_character.json").read_text())
DDB = DndBeyond()
NOW = datetime(2026, 12, 14, tzinfo=UTC)


def raw():
    return copy.deepcopy(FIXTURE["data"])


def parse(data):
    return DDB.parse(data, NOW)


# ---- parser -------------------------------------------------------------------------------------


def test_parses_the_sample_sheet():
    p = parse(raw())
    s = p.snapshot
    assert s.name == "Brannoc Stoutheart" and s.ancestry == "Hill Dwarf" and s.background == "Soldier"
    assert s.external_id == "123456789" and s.url == "https://www.dndbeyond.com/characters/123456789"
    assert s.level == 5 and s.xp == 6500
    assert s.class_summary == "Fighter (Champion) 4 / Rogue 1"
    # base + race/class bonuses, CHA from the sheet's bonus box, INT from its override box
    assert s.abilities == {"str": 17, "dex": 14, "con": 16, "int": 11, "wis": 13, "cha": 9}
    assert s.hp_max == 33 + (3 + 1) * 5  # base + (CON mod + hill dwarf toughness) per level
    # chain mail 16 + shield 2 + attuned ring 1; the unattuned cloak doesn't count
    assert s.ac == 19 and s.ac_estimated
    assert s.speed == 25
    assert s.currencies == {"cp": 15, "sp": 30, "ep": 0, "gp": 150, "pp": 2} and s.gold_value() == 173
    assert [m.name for m in s.magic_items] == ["Ring of Protection", "Cloak of Protection", "Grandfather's Axe"]
    assert s.item_count == 6
    assert [(x.name, x.level) for x in s.spells] == [("Fire Bolt", 0), ("Shield", 1)]
    assert s.feats == ["Iron Grit", "Magic Initiate"]
    assert {(h.kind, h.name) for h in s.homebrew} == {("item", "Grandfather's Axe"), ("feat", "Iron Grit")}
    assert p.backstory == "Raised in the Iron Hills."
    assert p.avatar_url == "https://www.dndbeyond.com/avatars/1/2/3.jpeg"


def test_snapshot_keeps_nothing_about_the_owners_account_or_other_campaigns():
    dumped = json.dumps(parse(raw()).snapshot.model_dump(mode="json"))
    for secret in ("playerone", "someone-else", "A different campaign", "otherplayer", "locket", "Iron Hills"):
        assert secret not in dumped


def test_unreadable_sections_become_warnings():
    data = raw()
    data["stats"] = "nonsense"
    data["classes"] = [{"definition": None, "level": "x"}]
    data["inventory"] = None
    s = parse(data).snapshot
    assert s.name == "Brannoc Stoutheart"
    assert s.abilities == {} and s.hp_max is None and s.ac is None
    assert any("ability scores" in w for w in s.warnings)


def rich():
    """The sample sheet with the parts a fuller import reads: proficiencies, features, containers,
    spell details and slot tables."""
    data = raw()
    data["classes"][0]["id"] = 11  # Rogue 1
    data["classes"][1]["id"] = 12  # Fighter 4
    data["classes"][0]["classFeatures"] = [
        {"definition": {"name": "Expertise", "requiredLevel": 1}},
        {"definition": {"name": "Sneak Attack", "requiredLevel": 1}},
        {"definition": {"name": "Cunning Action", "requiredLevel": 2}},  # not reached yet
        {"definition": {"name": "Proficiencies", "requiredLevel": 1}},  # boilerplate, dropped
    ]
    data["classes"][1]["classFeatures"] = [
        {"definition": {"name": "Second Wind", "requiredLevel": 1}},
        {"definition": {"name": "Improved Critical", "requiredLevel": 3}},
        {"definition": {"name": "Core Fighter Traits", "requiredLevel": 1}},
    ]
    data["race"]["racialTraits"] = [{"definition": {"name": "Dwarven Resilience"}},
                                    {"definition": {"name": "Speed"}}]
    data["modifiers"]["class"] += [
        {"type": "proficiency", "subType": "strength-saving-throws"},
        {"type": "proficiency", "subType": "constitution-saving-throws"},
        {"type": "proficiency", "subType": "athletics"},
        {"type": "proficiency", "subType": "stealth"},
        {"type": "expertise", "subType": "stealth"},
        {"type": "proficiency", "subType": "heavy-armor", "friendlySubtypeName": "Heavy Armor"},
        {"type": "proficiency", "subType": "martial-weapons", "friendlySubtypeName": "Martial Weapons"},
        {"type": "proficiency", "subType": "thieves-tools", "friendlySubtypeName": "Thieves' Tools"},
    ]
    data["modifiers"]["race"] += [
        {"type": "language", "subType": "dwarvish", "friendlySubtypeName": "Dwarvish"},
        {"type": "language", "subType": "common", "friendlySubtypeName": "Common"},
    ]
    data["inventory"] += [
        {"id": 50, "quantity": 1, "equipped": True, "definition": {"name": "Backpack", "filterType": "Other Gear",
                                                                   "weight": 5, "cost": 2, "isContainer": True}},
        {"id": 51, "quantity": 10, "containerEntityId": 50,
         "definition": {"name": "Torch", "filterType": "Other Gear", "weight": 1, "cost": 0.01}},
        {"id": 52, "quantity": 2, "containerEntityId": 50,
         "definition": {"name": "Potion of Healing", "filterType": "Potion", "magic": True, "rarity": "Common",
                        "cost": 50}},
    ]
    data["classSpells"] = [{"characterClassId": 11, "spells": [
        {"definition": {"name": "Shield", "level": 1, "school": "Abjuration"}, "prepared": False},
        {"definition": {"name": "Detect Magic", "level": 1, "school": "Divination", "ritual": True,
                        "concentration": True}, "alwaysPrepared": True},
    ]}]
    return data


def test_fuller_sheet():
    s = parse(rich()).snapshot
    assert s.proficiency_bonus == 3
    # STR 17 (+3) and CON 16 (+3) proficient (+3), all saves +1 from the attuned ring
    assert s.saves == {"str": 7, "dex": 3, "con": 7, "int": 1, "wis": 2, "cha": 0}
    assert s.save_proficient == ["str", "con"]
    assert s.skills["Athletics"] == 6 and s.skills["Stealth"] == 2 + 6 and s.skills["Arcana"] == 0
    assert s.skill_prof == {"Athletics": "proficient", "Stealth": "expertise"}
    assert s.initiative == 2 and s.passives == {"perception": 11, "investigation": 10, "insight": 11}
    assert s.senses == {"darkvision": 60} and s.languages == ["Common", "Dwarvish"]
    assert s.proficiencies == {"armor": ["Heavy Armor"], "weapons": ["Martial Weapons"], "tools": ["Thieves' Tools"]}
    assert [(f.name, f.source, f.level) for f in s.features] == [
        ("Second Wind", "Fighter", 1), ("Improved Critical", "Fighter", 3),
        ("Expertise", "Rogue", 1), ("Sneak Attack", "Rogue", 1), ("Dwarven Resilience", "Species", 0),
    ]
    torch = next(g for g in s.gear if g.name == "Torch")
    assert torch.quantity == 10 and torch.container == "Backpack" and torch.cost_gp == 0.01
    assert next(g for g in s.gear if g.name == "Backpack").container == ""
    assert len(s.gear) == 9 and s.item_count == 9
    spells = {x.name: x for x in s.spells}
    # Shield is both a Rogue spell (not prepared) and a feat spell (always usable)
    assert spells["Shield"].prepared and spells["Shield"].source == "Rogue" and spells["Shield"].school == "Abjuration"
    dm_ = spells["Detect Magic"]
    assert dm_.always and dm_.prepared and dm_.ritual and dm_.concentration
    assert spells["Fire Bolt"].source == "Feat" and spells["Fire Bolt"].prepared


def test_known_casters_count_every_spell_as_prepared():
    data = raw()
    data["classes"][0]["id"] = 11
    data["spells"] = {}
    data["classSpells"] = [{"characterClassId": 11, "spells": [{"definition": {"name": "Sleep", "level": 1}}]}]
    assert parse(data).snapshot.spells[0].prepared


def test_spell_slots_single_multiclass_and_pact():
    table = [[0] * 9 for _ in range(21)]
    for lvl, row in enumerate(ddb_mod.FULL_CASTER_SLOTS):
        table[lvl] = row + [0] * (9 - len(row))
    wizard = {"name": "Wizard", "spellRules": {"levelSpellSlots": table, "multiClassSpellSlotDivisor": 1}}
    half = [[0] * 9 for _ in range(21)]
    half[2] = [2] + [0] * 8
    half[5] = [4, 2] + [0] * 7
    paladin = {"name": "Paladin", "spellRules": {"levelSpellSlots": half, "multiClassSpellSlotDivisor": 2}}
    pact = [[0] * 9 for _ in range(21)]
    pact[3] = [0, 2] + [0] * 7
    warlock = {"name": "Warlock", "spellRules": {"levelSpellSlots": pact, "multiClassSpellSlotDivisor": 0}}

    data = raw()
    data["classes"] = [{"level": 5, "definition": paladin}]
    s = parse(data).snapshot
    assert s.spell_slots == {"1": 4, "2": 2} and s.pact_slots == {}

    data["classes"] = [{"level": 5, "definition": paladin}, {"level": 3, "definition": wizard}]
    s = parse(data).snapshot
    assert s.spell_slots == {"1": 4, "2": 3, "3": 2}  # caster level 2 + 3 = 5

    data["classes"] = [{"level": 5, "definition": paladin}, {"level": 3, "definition": warlock}]
    s = parse(data).snapshot
    assert s.spell_slots == {"1": 4, "2": 2} and s.pact_slots == {"level": 2, "count": 2}

    # A fighter's own rules have no slots; the Eldritch Knight subclass's do.
    third = [[0] * 9 for _ in range(21)]
    third[3] = [2] + [0] * 8
    data["classes"] = [{"level": 3, "definition": {"name": "Fighter"},
                        "subclassDefinition": {"name": "Eldritch Knight", "spellRules": {"levelSpellSlots": third}}}]
    assert parse(data).snapshot.spell_slots == {"1": 2}


def test_old_snapshots_still_read():
    old = {k: v for k, v in parse(raw()).snapshot.model_dump(mode="json").items()
           if k not in ("gear", "saves", "skills", "features", "spell_slots")}
    for sp in old["spells"]:
        for k in ("source", "prepared", "always", "school", "ritual", "concentration"):
            sp.pop(k)
    snap = sheets_mod.SheetSnapshot.model_validate(old)
    assert snap.gear == [] and snap.spells[0].prepared is False
    # Reading a fuller sheet over an old snapshot saves the new parts as "other details".
    changes = sheets_mod.diff_sheets(old, parse(raw()).snapshot)
    assert [c["field"] for c in changes] == ["details"] and not changes[0]["review"]


def test_ac_override_and_unarmoured_defence():
    data = raw()
    data["characterValues"] = [{"typeId": 1, "value": 21}]
    s = parse(data).snapshot
    assert s.ac == 21 and not s.ac_estimated

    monk = raw()
    monk["inventory"] = []
    monk["modifiers"]["class"].append({"type": "set", "subType": "unarmored-armor-class", "statId": 5, "value": None})
    assert parse(monk).snapshot.ac == 10 + 2 + 1  # DEX 14, WIS 13


def test_override_hit_points_wins():
    data = raw()
    data["overrideHitPoints"] = 77
    assert parse(data).snapshot.hp_max == 77


@pytest.mark.parametrize("ref,expected", [
    ("https://www.dndbeyond.com/characters/123456789", "123456789"),
    ("https://dndbeyond.com/characters/123456789/builder#/class", "123456789"),
    ("https://www.dndbeyond.com/profile/someone/characters/42", "42"),
    ("www.dndbeyond.com/characters/7?x=1", "7"),
    ("https://ddb.ac/characters/99", "99"),
    ("  123456789 ", "123456789"),
])
def test_link_forms(ref, expected):
    assert DDB.parse_ref(ref) == expected


@pytest.mark.parametrize("ref", [
    "https://evil.example/characters/1", "https://www.dndbeyond.com.evil.example/characters/1",
    "https://www.dndbeyond.com/monsters/1", "file:///etc/passwd", "12/../../x", "",
])
def test_rejects_other_links(ref):
    with pytest.raises(SheetImportError):
        DDB.parse_ref(ref)


def test_portrait_hosts():
    assert DDB.portrait_allowed("https://www.dndbeyond.com/avatars/1.jpeg")
    assert not DDB.portrait_allowed("http://www.dndbeyond.com/avatars/1.jpeg")
    assert not DDB.portrait_allowed("https://dndbeyond.com.evil.example/a.png")
    assert not DDB.portrait_allowed("https://169.254.169.254/latest")
    assert not DDB.portrait_allowed("https://user@www.dndbeyond.com/a.png")


# ---- fetching -----------------------------------------------------------------------------------


def fake_transport(monkeypatch, handler):
    real = httpx.Client
    seen = []

    def client(*a, **kw):
        def wrapped(request):
            seen.append(str(request.url))
            return handler(request)
        return real(*a, transport=httpx.MockTransport(wrapped), **kw)

    monkeypatch.setattr(ddb_mod.httpx, "Client", client)
    return seen


def test_fetch_builds_the_url_from_the_id_and_unwraps(monkeypatch):
    seen = fake_transport(monkeypatch, lambda r: httpx.Response(200, json=FIXTURE))
    assert DDB.fetch("123456789")["name"] == "Brannoc Stoutheart"
    assert seen == ["https://character-service.dndbeyond.com/character/v5/character/123456789"]


@pytest.mark.parametrize("response,code", [
    (httpx.Response(403, json={"success": False}), "not_public"),
    # What D&D Beyond really sends for a sheet that isn't Public.
    (httpx.Response(403, json={"id": None, "success": False, "message": "An unexpected error has occurred",
                               "data": {"serverMessage": "Unauthorized Access Attempt."}}), "not_public"),
    # A firewall's page is not the same thing as a private sheet.
    (httpx.Response(403, text="<html>Access denied</html>"), "blocked"),
    (httpx.Response(302, headers={"location": "https://evil.example/x"}), "unavailable"),
    (httpx.Response(404), "not_found"),
    (httpx.Response(429), "unavailable"),
    (httpx.Response(200, text="<html>Just a moment...</html>"), "blocked"),
    (httpx.Response(200, json={"success": True, "data": {"no": "name"}}), "bad_data"),
    (httpx.Response(200, content=b"x" * (ddb_mod.MAX_BYTES + 10)), "too_large"),
])
def test_fetch_failures(monkeypatch, response, code):
    fake_transport(monkeypatch, lambda r: response)
    with pytest.raises(SheetImportError) as e:
        DDB.fetch("1")
    assert e.value.code == code


def test_fetch_follows_redirects_within_dndbeyond(monkeypatch):
    def handler(r):
        if r.url.path.endswith("/v5/character/7"):
            return httpx.Response(301, headers={"location": "/character/v6/character/7"})
        return httpx.Response(200, json={**FIXTURE, "id": 7, "pagination": None})
    seen = fake_transport(monkeypatch, handler)
    assert DDB.fetch("7")["name"] == "Brannoc Stoutheart"
    assert seen[-1] == "https://character-service.dndbeyond.com/character/v6/character/7"


def test_pasted_refusal_says_to_make_the_sheet_public():
    with pytest.raises(SheetImportError) as e:
        DDB.unwrap({"success": False, "message": "An unexpected error has occurred",
                    "data": {"serverMessage": "Unauthorized Access Attempt."}})
    assert e.value.code == "not_public" and "Public" in e.value.message


# ---- API ----------------------------------------------------------------------------------------


@pytest.fixture
def ddb(monkeypatch):
    calls = []

    def fetch(self, ext_id):
        calls.append(ext_id)
        d = raw()
        d["id"] = int(ext_id)
        return d

    monkeypatch.setattr(DndBeyond, "fetch", fetch)
    monkeypatch.setattr(sheets_mod, "_copy_portrait", lambda *a, **kw: None)
    return calls


def imp(u, world, **body):
    return u.post(f"/api/campaigns/{world['cid']}/sheet-imports", json=body)


def test_import_by_link_then_create(world, ddb):
    p1, p2, dm = world["p1"], world["p2"], world["dm"]
    r = imp(p1, world, url="https://www.dndbeyond.com/characters/123456789")
    assert r.status_code == 201, r.text
    out = r.json()
    assert ddb == ["123456789"]
    assert out["prefill"]["name"] == "Brannoc Stoutheart"
    assert out["prefill"]["char_class"] == "Fighter (Champion) 4 / Rogue 1"
    assert out["prefill"]["biography"] == "Raised in the Iron Hills."
    rep = out["report"]
    assert rep["level"] == 5 and rep["campaign_start_level"] == 1 and rep["level_above_start"]
    assert rep["gold"] == 173 and rep["gold_above_start"] and not rep["player_supplied"]
    assert len(rep["homebrew"]) == 2 and rep["magic_items"] == 3 and rep["duplicates"] == []

    c = p1.post(f"/api/campaigns/{world['cid']}/characters",
                json={"name": "Brannoc", "import_id": out["id"]}).json()
    assert c["sheet_provider"] == "dndbeyond" and c["sheet_synced_at"]
    assert c["sheet"]["abilities"]["str"] == 17 and c["sheet_report"]["level"] == 5
    assert c["sheet_url"] == "https://www.dndbeyond.com/characters/123456789"

    # The DM sees the sheet and the report; after approval other players see the sheet but not the report.
    seen = dm.get(f"/api/characters/{c['id']}").json()
    assert seen["sheet"]["ac"] == 19 and seen["sheet_report"]["homebrew"]
    dm.post(f"/api/characters/{c['id']}/review", json={"decision": "approve"})
    other = p2.get(f"/api/characters/{c['id']}").json()
    assert other["sheet"]["ac"] == 19 and "homebrew" not in other["sheet"] and other["sheet_report"] is None

    # An import is used once.
    again = p1.post(f"/api/campaigns/{world['cid']}/characters", json={"name": "Twin", "import_id": out["id"]})
    assert again.status_code == 400


def test_same_sheet_twice_is_flagged_and_blocked(world, ddb):
    p1, p2 = world["p1"], world["p2"]
    first = imp(p1, world, url="https://www.dndbeyond.com/characters/5").json()
    p1.post(f"/api/campaigns/{world['cid']}/characters", json={"name": "A", "import_id": first["id"]})
    second = imp(p2, world, url="https://www.dndbeyond.com/characters/5").json()
    assert second["report"]["duplicates"][0]["name"] == "A"
    r = p2.post(f"/api/campaigns/{world['cid']}/characters", json={"name": "B", "import_id": second["id"]})
    assert r.status_code == 409


def test_cannot_use_someone_elses_import(world, ddb):
    out = imp(world["p1"], world, url="https://www.dndbeyond.com/characters/8").json()
    r = world["p2"].post(f"/api/campaigns/{world['cid']}/characters", json={"name": "Thief", "import_id": out["id"]})
    assert r.status_code == 400


def test_paste_json_is_marked_player_supplied(world, ddb):
    out = imp(world["p1"], world, data=FIXTURE)
    assert out.status_code == 201, out.text
    body = out.json()
    assert ddb == []  # nothing fetched
    assert body["report"]["player_supplied"] and body["snapshot"]["abilities"]["con"] == 16
    bare = imp(world["p1"], world, data=raw())
    assert bare.status_code == 201


def test_bad_requests(world, ddb):
    p1 = world["p1"]
    assert imp(p1, world, url="https://evil.example/characters/1").status_code == 400
    assert imp(p1, world).status_code == 422
    assert imp(p1, world, url="https://www.dndbeyond.com/characters/1", data=raw()).status_code == 422
    assert imp(p1, world, data={"hello": "world"}).status_code == 422
    assert imp(p1, world, provider="nope", url="1").status_code == 400


def test_fetch_failure_is_recorded(world, monkeypatch, engine):
    def fail(self, ext_id):
        raise SheetImportError("not_public", "Make it public")

    monkeypatch.setattr(DndBeyond, "fetch", fail)
    r = imp(world["p1"], world, url="https://www.dndbeyond.com/characters/3")
    assert r.status_code == 422 and r.json()["detail"] == "Make it public"
    from sqlalchemy import text
    with engine.connect() as conn:
        row = conn.execute(text("SELECT status, error FROM character_sheet_imports")).one()
    assert row.status == "failed" and row.error.startswith("not_public")


def test_unexpected_parse_error_is_recorded_not_a_500(world, monkeypatch, engine, ddb):
    def boom(self, raw, fetched_at):
        raise KeyError("surprise")

    monkeypatch.setattr(DndBeyond, "parse", boom)
    r = imp(world["p1"], world, url="https://www.dndbeyond.com/characters/4")
    assert r.status_code == 502 and "pasting" in r.json()["detail"].lower()
    from sqlalchemy import text
    with engine.connect() as conn:
        row = conn.execute(text("SELECT status, error FROM character_sheet_imports")).one()
    assert row.status == "failed" and row.error.startswith("internal")


def test_link_import_can_be_switched_off(world, monkeypatch):
    monkeypatch.setenv("DDB_IMPORT_ENABLED", "false")
    get_settings.cache_clear()
    try:
        assert world["p1"].get("/api/sheet-providers").json() == [
            {"key": "dndbeyond", "name": "D&D Beyond", "link_import": False}]
        r = imp(world["p1"], world, url="https://www.dndbeyond.com/characters/3")
        assert r.status_code == 503
        monkeypatch.setattr(sheets_mod, "_copy_portrait", lambda *a, **kw: None)
        assert imp(world["p1"], world, data=FIXTURE).status_code == 201  # pasting still works
    finally:
        monkeypatch.delenv("DDB_IMPORT_ENABLED")
        get_settings.cache_clear()


def test_portrait_is_copied_and_cleaned(world, monkeypatch):
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buf, "PNG")
    png = buf.getvalue()
    real = httpx.Client
    seen = []

    def client(*a, **kw):
        def handler(request):
            seen.append(str(request.url))
            if "character-service" in str(request.url):
                return httpx.Response(200, json=FIXTURE)
            return httpx.Response(200, content=png, headers={"content-type": "image/png"})
        return real(*a, transport=httpx.MockTransport(handler), **kw)

    monkeypatch.setattr(httpx, "Client", client)
    out = imp(world["p1"], world, url="https://www.dndbeyond.com/characters/123456789").json()
    assert seen[-1] == "https://www.dndbeyond.com/avatars/1/2/3.jpeg"
    assert out["portrait_id"]
    assert world["p1"].get(f"/api/media/{out['portrait_id']}").status_code == 200


def test_players_can_hide_sections_from_other_players_but_not_the_dm(world, ddb):
    p1, p2, dm = world["p1"], world["p2"], world["dm"]
    out = imp(p1, world, url="https://www.dndbeyond.com/characters/77").json()
    c = p1.post(f"/api/campaigns/{world['cid']}/characters",
                json={"name": "Brannoc", "biography": "Secret past", "import_id": out["id"]}).json()
    dm.post(f"/api/characters/{c['id']}/review", json={"decision": "approve"})

    # Nothing hidden: other players see the sheet, minus the DM's import notes.
    other = p2.get(f"/api/characters/{c['id']}").json()
    assert other["sheet"]["abilities"]["str"] == 17 and other["sheet"]["spells"]
    assert "homebrew" not in other["sheet"] and "warnings" not in other["sheet"]
    assert other["biography"] == "Secret past" and other["hidden_sections"] == []

    r = p1.patch(f"/api/characters/{c['id']}", json={"hidden_sections": ["spells", "magic_items", "biography", "spells"]})
    assert r.status_code == 200 and r.json()["hidden_sections"] == ["biography", "magic_items", "spells"]

    other = p2.get(f"/api/characters/{c['id']}").json()
    assert "spells" not in other["sheet"] and "magic_items" not in other["sheet"] and "item_count" not in other["sheet"]
    assert "gear" not in other["sheet"] and "spell_slots" not in other["sheet"]
    assert other["sheet"]["saves"]["str"] == 4  # "skills" not hidden
    assert other["sheet"]["abilities"]["str"] == 17 and other["sheet"]["ac"] == 19
    assert other["biography"] == ""
    listed = {x["id"]: x for x in p2.get(f"/api/campaigns/{world['cid']}/characters").json()}[c["id"]]
    assert "spells" not in listed["sheet"] and listed["biography"] == ""

    for viewer in (p1, dm):
        full = viewer.get(f"/api/characters/{c['id']}").json()
        assert full["sheet"]["spells"] and full["biography"] == "Secret past"
        assert full["hidden_sections"] == ["biography", "magic_items", "spells"]

    assert p1.patch(f"/api/characters/{c['id']}", json={"hidden_sections": ["diary"]}).status_code == 422
    assert p2.patch(f"/api/characters/{c['id']}", json={"hidden_sections": []}).status_code == 403


# ---- refresh and review -------------------------------------------------------------------------


@pytest.fixture
def sheet_store(monkeypatch):
    """A fake D&D Beyond whose sheet the test can change between reads."""
    state = {"data": raw()}

    def fetch(self, ext_id):
        d = copy.deepcopy(state["data"])
        d["id"] = int(ext_id)
        return d

    monkeypatch.setattr(DndBeyond, "fetch", fetch)
    monkeypatch.setattr(sheets_mod, "_copy_portrait", lambda *a, **kw: None)
    return state


def approved_import(world, ext="123456789"):
    out = imp(world["p1"], world, url=f"https://www.dndbeyond.com/characters/{ext}").json()
    c = world["p1"].post(f"/api/campaigns/{world['cid']}/characters", json={"name": "Brannoc", "import_id": out["id"]}).json()
    world["dm"].post(f"/api/characters/{c['id']}/review", json={"decision": "approve"})
    return c


def refresh(u, c, **body):
    return u.post(f"/api/characters/{c['id']}/sheet-refresh", json=body)


def test_refresh_unchanged_and_small_changes_apply_directly(world, sheet_store):
    p1 = world["p1"]
    c = approved_import(world)
    r = refresh(p1, c).json()
    assert r["result"] == "unchanged"

    sheet_store["data"]["removedHitPoints"] = 20  # current HP isn't tracked: still unchanged
    sheet_store["data"]["baseHitPoints"] = 40
    sheet_store["data"]["classSpells"][0]["spells"].append({"definition": {"name": "Haste", "level": 3}})
    r = refresh(p1, c).json()
    assert r["result"] == "applied" and not r["pending"]
    assert {x["field"] for x in r["applied"]} == {"hp_max", "spells.added"}
    now = p1.get(f"/api/characters/{c['id']}").json()
    assert now["sheet"]["hp_max"] == 60 and now["sheet_review"] is None


def test_level_and_class_changes_wait_for_the_dm(world, sheet_store):
    p1, p2, dm = world["p1"], world["p2"], world["dm"]
    c = approved_import(world)
    sheet_store["data"]["classes"][1]["level"] = 5  # Fighter 4 -> 5
    sheet_store["data"]["baseHitPoints"] = 39
    sheet_store["data"]["inventory"].append({"equipped": False, "definition": {"id": 1, "name": "Flame Tongue", "magic": True}})
    r = refresh(p1, c).json()
    assert r["result"] == "review"
    assert {x["field"] for x in r["pending"]} == {"level", "classes", "magic_items.added"}
    assert {x["field"] for x in r["applied"]} == {"hp_max", "gear"}

    mine = p1.get(f"/api/characters/{c['id']}").json()
    assert mine["sheet"]["level"] == 5 and mine["sheet"]["hp_max"] == 39 + 4 * 6  # level held back, HP applied
    assert mine["sheet"]["classes"][0]["level"] == 4  # held back
    assert "Flame Tongue" not in [m["name"] for m in mine["sheet"]["magic_items"]]
    assert "Flame Tongue" not in [g["name"] for g in mine["sheet"]["gear"]]
    assert mine["sheet_review"]["changes"][0]["review"]
    assert p2.get(f"/api/characters/{c['id']}").json()["sheet_review"] is None
    assert "character.sheet_review" in [n["kind"] for n in dm.get("/api/notifications").json()]

    imp_id = mine["sheet_review"]["import_id"]
    assert p1.post(f"/api/sheet-imports/{imp_id}/review", json={"decision": "approve"}).status_code == 403
    r = dm.post(f"/api/sheet-imports/{imp_id}/review", json={"decision": "approve"})
    assert r.status_code == 200, r.text
    after = p1.get(f"/api/characters/{c['id']}").json()
    assert after["sheet"]["level"] == 6 and after["sheet_review"] is None
    assert after["char_class"] == "Fighter (Champion) 5 / Rogue 1"
    assert "Flame Tongue" in [m["name"] for m in after["sheet"]["magic_items"]]
    assert dm.post(f"/api/sheet-imports/{imp_id}/review", json={"decision": "approve"}).status_code == 409

    hist = p1.get(f"/api/characters/{c['id']}/sheet-imports").json()
    assert [h["status"] for h in hist][:2] == ["applied", "applied"]


def test_new_feats_wait_for_the_dm_and_gear_changes_apply(world, sheet_store):
    p1 = world["p1"]
    c = approved_import(world)
    sheet_store["data"]["feats"].append({"definition": {"name": "Tough"}})
    sheet_store["data"]["inventory"][0]["quantity"] = 2
    r = refresh(p1, c).json()
    assert [x["field"] for x in r["pending"]] == ["feats.added"]
    gear = next(x for x in r["applied"] if x["field"] == "gear")
    assert gear["old"] == ["1 × Chain Mail"] and gear["new"] == ["2 × Chain Mail"]
    mine = p1.get(f"/api/characters/{c['id']}").json()["sheet"]
    assert "Tough" not in mine["feats"]


def test_dm_copies_sheet_gear_into_marches(world, sheet_store):
    p1, p2, dm = world["p1"], world["p2"], world["dm"]
    sheet_store["data"] = rich()
    out = imp(p1, world, url="https://www.dndbeyond.com/characters/123456789").json()
    c = p1.post(f"/api/campaigns/{world['cid']}/characters", json={"name": "Brannoc", "import_id": out["id"]}).json()
    # A campaign item that already exists is reused, matched by name whatever its case.
    torch = dm.post(f"/api/campaigns/{world['cid']}/items", json={"name": "torch"}).json()

    assert dm.post(f"/api/characters/{c['id']}/sheet-gear/copy", json={}).status_code == 409  # not approved yet
    dm.post(f"/api/characters/{c['id']}/review", json={"decision": "approve"})

    view = p1.get(f"/api/characters/{c['id']}/sheet-gear").json()
    assert not view["can_copy"] and view["copied_at"] is None
    lines = {x["name"]: x for x in view["lines"]}
    assert lines["Torch"]["item_id"] == torch["id"] and lines["Torch"]["short"] == 10
    assert lines["Potion of Healing"]["magic"] and lines["Potion of Healing"]["item_id"] is None
    assert p2.get(f"/api/characters/{c['id']}/sheet-gear").status_code == 404
    assert p1.post(f"/api/characters/{c['id']}/sheet-gear/copy", json={}).status_code == 403

    assert dm.get(f"/api/characters/{c['id']}/sheet-gear").json()["can_copy"]
    r = dm.post(f"/api/characters/{c['id']}/sheet-gear/copy", json={"names": ["torch", "Potion of Healing"]})
    assert r.status_code == 201, r.text
    inv = {h["item"]["name"]: h for h in p1.get(f"/api/characters/{c['id']}/inventory").json()["holdings"]}
    assert set(inv) == {"torch", "Potion of Healing"} and inv["torch"]["quantity"] == 10
    potion = inv["Potion of Healing"]["item"]
    assert potion["category"] == "potion" and potion["consumable"] and potion["rarity"] == "common"
    assert potion["value"] == 50 and potion["value_currency"] == "gp"

    # The rest; running it again adds nothing twice.
    assert dm.post(f"/api/characters/{c['id']}/sheet-gear/copy", json={}).status_code == 201
    view = dm.get(f"/api/characters/{c['id']}/sheet-gear").json()
    assert view["copied_at"] and all(x["short"] == 0 for x in view["lines"])
    assert dm.post(f"/api/characters/{c['id']}/sheet-gear/copy", json={}).status_code == 409
    inv = {h["item"]["name"]: h["quantity"] for h in p1.get(f"/api/characters/{c['id']}/inventory").json()["holdings"]}
    assert inv["torch"] == 10 and inv["Chain Mail"] == 1 and len(inv) == 9


def test_dm_can_turn_changes_down_and_newer_refresh_supersedes(world, sheet_store):
    p1, dm = world["p1"], world["dm"]
    c = approved_import(world)
    sheet_store["data"]["classes"][0]["level"] = 2
    first = refresh(p1, c).json()
    sheet_store["data"]["classes"][0]["level"] = 3
    second = refresh(p1, c).json()
    assert dm.post(f"/api/sheet-imports/{first['import_id']}/review", json={"decision": "approve"}).status_code == 409
    r = dm.post(f"/api/sheet-imports/{second['import_id']}/review", json={"decision": "reject", "note": "Not yet"})
    assert r.status_code == 200
    now = p1.get(f"/api/characters/{c['id']}").json()
    assert now["sheet"]["level"] == 5 and now["sheet_review"] is None
    assert any("Not yet" in n["text"] for n in p1.get("/api/notifications").json())


def test_dm_refresh_applies_everything(world, sheet_store):
    c = approved_import(world)
    sheet_store["data"]["classes"][0]["level"] = 2
    r = refresh(world["dm"], c).json()
    assert r["result"] == "applied" and {x["field"] for x in r["applied"]} >= {"level", "classes"}


def test_refresh_guards(world, sheet_store):
    p1, p2 = world["p1"], world["p2"]
    c = approved_import(world)
    assert refresh(p2, c).status_code == 403
    assert refresh(p1, c, url="https://www.dndbeyond.com/characters/999").status_code == 409
    other = raw()
    other["id"] = 555
    assert refresh(p1, c, data=other).status_code == 409  # pasted a different character
    plain = p1.post(f"/api/campaigns/{world['cid']}/characters", json={"name": "Paper"}).json()
    assert refresh(p1, plain).status_code == 422  # no sheet linked yet
    # Linking a sheet to a character made by hand
    r = refresh(p1, plain, url="https://www.dndbeyond.com/characters/4242")
    assert r.status_code == 200 and r.json()["result"] == "applied"
    linked = p1.get(f"/api/characters/{plain['id']}").json()
    assert linked["sheet_provider"] == "dndbeyond" and linked["sheet"]["level"] == 5 and linked["sheet_report"]
    # ...but not one that's already in the campaign
    assert refresh(p2, p2.post(f"/api/campaigns/{world['cid']}/characters", json={"name": "Copy"}).json(),
                   url="https://www.dndbeyond.com/characters/4242").status_code == 409
