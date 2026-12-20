"""Factions, standing per character, reputation gates on signups and faction prices in shops."""

from tests.test_adventures import create, notes, signup
from tests.test_economy import gold, grant, item
from tests.test_shops import buy, shop, stock


def faction(w, **kw):
    r = w["dm"].post(f"/api/campaigns/{w['cid']}/factions", json={"name": "Lantern Guild", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def change(w, f, amount, **kw):
    r = w["dm"].post(f"/api/factions/{f['id']}/reputation", json={"amount": amount, "reason": "Helped out", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_factions_and_standing(party):
    dm, p1, p2 = party["dm"], party["p1"], party["p2"]
    cid = party["cid"]
    assert p1.post(f"/api/campaigns/{cid}/factions", json={"name": "Mine"}).status_code == 403
    g = faction(party, summary="Lamplighters and night watch")
    cult = faction(party, name="Hollow Choir", visible=False)
    assert [r["name"] for r in g["ranks"]][2] == "Neutral"
    assert [f["name"] for f in p1.get(f"/api/campaigns/{cid}/factions").json()] == ["Lantern Guild"]
    assert p1.get(f"/api/characters/{party['p1c']}/reputation").json()["standings"][0]["rank"] == "Neutral"

    change(party, g, 12, character_ids=[party["p1c"]])
    change(party, cult, -20, character_ids=[party["p1c"]])
    assert any("now Friendly" in n["text"] for n in p1.get("/api/notifications").json())
    assert not any("Hollow Choir" in n["text"] for n in p1.get("/api/notifications").json())
    rep = p1.get(f"/api/characters/{party['p1c']}/reputation").json()
    assert [(s["faction_name"], s["score"], s["rank"]) for s in rep["standings"]] == [("Lantern Guild", 12, "Friendly")]
    assert len(rep["history"]) == 1 and rep["history"][0]["reason"] == "Helped out"
    assert p2.get(f"/api/characters/{party['p1c']}/reputation").status_code == 404
    dm_rep = dm.get(f"/api/characters/{party['p1c']}/reputation").json()
    assert {s["faction_name"]: s["rank"] for s in dm_rep["standings"]} == {"Hollow Choir": "Hostile", "Lantern Guild": "Friendly"}
    # Players see their own standings in the list; DMs see everyone's.
    mine = p1.get(f"/api/campaigns/{cid}/factions").json()[0]["standings"]
    assert [(s["character_name"], s["score"]) for s in mine] == [("p1-hero", 12)]
    assert len(dm.get(f"/api/campaigns/{cid}/factions").json()[1]["standings"]) == 1

    # Changes for everyone who attended an adventure.
    a = create(party, max_players=3)
    for p in ("p1", "p2"):
        signup(party, p, a["id"])
    dm.post(f"/api/adventures/{a['id']}/complete", json={})
    g = change(party, g, -3, adventure_id=a["id"])
    assert {s["character_name"]: s["score"] for s in g["standings"]} == {"p1-hero": 9, "p2-hero": -3}
    assert "reputation.change" in notes(p2)

    # Ranks are editable and re-label standings.
    r = dm.patch(f"/api/factions/{g['id']}", json={"ranks": [{"name": "Stranger", "min": -100}, {"name": "Lamplighter", "min": 5}]})
    assert {s["character_name"]: s["rank"] for s in r.json()["standings"]} == {"p1-hero": "Lamplighter", "p2-hero": "Stranger"}
    assert dm.patch(f"/api/factions/{g['id']}", json={"ranks": [{"name": "A", "min": 1}, {"name": "B", "min": 1}]}).status_code == 422


def test_reputation_gates_signups(party):
    dm = party["dm"]
    g = faction(party)
    a = create(party, rep_requirements=[{"faction_id": g["id"], "min": 10}], max_players=1)
    assert a["rep_requirements"][0]["label"] == "Friendly with Lantern Guild"
    r = signup(party, "p1", a["id"])
    assert r.status_code == 409 and "Friendly with Lantern Guild" in r.json()["detail"]
    change(party, g, 10, character_ids=[party["p1c"], party["p2c"]])
    assert signup(party, "p1", a["id"]).status_code == 201
    assert signup(party, "p2", a["id"]).status_code == 201  # waitlisted
    # p2 falls out of favour while waiting: dropped instead of promoted.
    change(party, g, -5, character_ids=[party["p2c"]])
    p1_signup = next(s for s in dm.get(f"/api/adventures/{a['id']}").json()["signups"] if s["character_name"] == "p1-hero")
    party["p1"].delete(f"/api/signups/{p1_signup['id']}")
    sts = {s["character_name"]: s["status"] for s in dm.get(f"/api/adventures/{a['id']}").json()["signups"]}
    assert "p2-hero" not in sts or sts["p2-hero"] == "withdrawn"
    # Hidden factions don't give themselves away to players.
    cult = faction(party, name="Hollow Choir", visible=False)
    b = create(party, rep_requirements=[{"faction_id": cult["id"], "min": 0}])
    assert party["p1"].get(f"/api/adventures/{b['id']}").json()["rep_requirements"][0]["label"] == \
        "the favour of someone you haven't met"
    assert dm.post(f"/api/campaigns/{party['cid']}/adventures", json={
        "title": "x", "rep_requirements": [{"faction_id": party["p1c"], "min": 1}]}).status_code == 422


def test_faction_shop_prices(party):
    g = faction(party)
    s = shop(party, faction_id=g["id"])
    potion = item(party)
    line = stock(party, s, potion)  # 50 gp
    grant(party, party["p1c"], coins={"gp": 500})
    change(party, g, 25, character_ids=[party["p1c"]])  # Honoured: 90%
    r = buy(party, "p1", s, line, 3)
    assert r.status_code == 201, r.text
    assert r.json()["money"] == {"gp": -135}
    change(party, g, -30, character_ids=[party["p1c"]])  # -5 is Unfriendly: 115%
    buy(party, "p1", s, line, 1)
    assert gold(party["p1"], party["p1c"]) == 500 - 135 - 58  # 57.5 rounds up
