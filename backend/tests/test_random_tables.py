"""Random tables: weights, dice and nested tables, terrain and hub areas, rumours."""

import random

from app.modules.tables.service import expand, matches_terrain, pick
from tests.test_hubs import hub
from tests.test_maps import put


def table(w, **kw):
    r = w["dm"].post(f"/api/campaigns/{w['cid']}/random-tables", json={"name": "Forest encounters", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_pick_expand_and_terrain():
    rng = random.Random(1)
    assert pick([{"text": "a", "weight": 0}, {"text": "b", "weight": 1}], rng) == "b"
    assert pick([], rng) == ""
    tables = {"weather": [{"text": "Rain", "weight": 1}], "loop": [{"text": "[[loop]]", "weight": 1}]}
    out = expand("{2d6} wolves in the [[Weather]] and [[nowhere]] {bad}", lambda n: tables.get(n.lower()))
    n, rest = out.split(" ", 1)
    assert 2 <= int(n) <= 12 and rest == "wolves in the Rain and nowhere {bad}"
    assert expand("[[loop]]", lambda n: tables.get(n)) == "loop"  # stops after a few levels
    assert matches_terrain([], None, None)
    assert matches_terrain(["forest"], "forest-dense", "Forest")
    assert not matches_terrain(["Hills"], "forest", "Forest")


def test_tables_are_dm_only_and_roll(party):
    t = table(party, entries=[{"text": "{1d4+2} goblins", "weight": 1}])
    assert party["p1"].get(f"/api/campaigns/{party['cid']}/random-tables").status_code == 403
    assert party["p1"].post(f"/api/random-tables/{t['id']}/roll", json={}).status_code == 403
    r = party["dm"].post(f"/api/random-tables/{t['id']}/roll", json={})
    assert r.status_code == 200, r.text
    assert r.json()["result"].endswith(" goblins") and 3 <= int(r.json()["result"].split()[0]) <= 6
    # A 1% table hardly ever fires; a failed check is an empty result, still logged.
    t2 = table(party, name="Rare", chance=1, entries=[{"text": "Dragon"}])
    results = {party["dm"].post(f"/api/random-tables/{t2['id']}/roll", json={}).json()["result"] for _ in range(5)}
    assert results <= {"", "Dragon"}
    log = party["dm"].get(f"/api/campaigns/{party['cid']}/random-rolls").json()
    assert len(log) == 6 and log[-1]["table_name"] == "Forest encounters" and log[-1]["rolled_by"]
    r = party["dm"].put(f"/api/random-tables/{t['id']}", json={"name": "Woods", "entries": [{"text": "Owl"}]})
    assert r.json()["name"] == "Woods"
    assert party["dm"].delete(f"/api/random-tables/{t['id']}").status_code == 204
    assert party["dm"].get(f"/api/campaigns/{party['cid']}/random-rolls").json()[-1]["table_name"] == "Forest encounters"


def test_roll_for_a_hex_by_terrain_and_hub(party):
    w = party
    cell = put(w["dm"], w, 0, 0, "forest").json()
    put(w["dm"], w, 1, 0, "forest")
    put(w["dm"], w, 6, 0, "forest")
    put(w["dm"], w, 2, 0, "hills")
    town = hub(w, hex_id=cell["id"])
    table(w, name="Forest", terrains=["Forest"], entries=[{"text": "Wolves"}])
    table(w, name="Near town", terrains=["forest"], hub_id=town["id"], hub_radius=2, entries=[{"text": "Poachers"}])
    table(w, name="Anywhere weather", kind="weather", entries=[{"text": "Fog"}])
    table(w, name="Hill rumours", kind="rumour", terrains=["Hills"], entries=[{"text": "A giant sleeps"}])

    def roll(q, kinds=None):
        body = {"map_id": w["map"], "q": q, "r": 0, **({"kinds": kinds} if kinds else {})}
        r = w["dm"].post(f"/api/campaigns/{w['cid']}/random-tables/roll-hex", json=body)
        assert r.status_code == 200, r.text
        return sorted(x["result"] for x in r.json())

    assert roll(1) == ["Fog", "Poachers"]  # the hub's own forest table wins near town
    assert roll(6) == ["Fog", "Wolves"]
    assert roll(2) == ["Fog"]
    assert roll(2, ["rumour"]) == ["A giant sleeps"]
    assert w["p1"].post(f"/api/campaigns/{w['cid']}/random-tables/roll-hex",
                        json={"map_id": w["map"], "q": 0, "r": 0}).status_code == 403


def test_rumour_roll_becomes_a_secret_lead(party):
    w = party
    t = table(w, name="Tavern talk", kind="rumour", entries=[{"text": "The miller's daughter saw lights on the moor"}])
    x = w["dm"].post(f"/api/random-tables/{t['id']}/roll", json={}).json()
    town = hub(w)
    r = w["dm"].post(f"/api/random-rolls/{x['id']}/rumour", json={"hub_id": town["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["lead_id"]
    assert w["dm"].post(f"/api/random-rolls/{x['id']}/rumour", json={}).status_code == 409
    leads = w["dm"].get(f"/api/campaigns/{w['cid']}/leads").json()
    assert [(x["title"], x["known"]) for x in leads] == [("The miller's daughter saw lights on the moor", False)]
    assert w["p1"].get(f"/api/campaigns/{w['cid']}/leads").json() == []
