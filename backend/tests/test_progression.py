from tests.test_adventures import create, signup


def level(u, char_id):
    return u.get(f"/api/characters/{char_id}").json()["level"]


def grant(w, char_id, currency, amount):
    r = w["dm"].post(f"/api/characters/{char_id}/ledger", json={"currency": currency, "amount": amount, "reason": "test"})
    assert r.status_code == 201, r.text


def test_every_campaign_has_milestone_levels(party):
    curs = {c["key"]: c for c in party["dm"].get(f"/api/campaigns/{party['cid']}/currencies").json()}
    assert curs["lvl"]["name"] == "Milestone levels" and curs["lvl"]["system"] and not curs["lvl"]["transferable"]
    assert party["admin"].delete(f"/api/currencies/{curs['lvl']['id']}").status_code == 409


def test_milestone_levels_and_switching_back(party):
    cid, c = party["cid"], party["p1c"]
    assert party["admin"].get(f"/api/campaigns/{cid}").json()["progression"] == "xp"
    grant(party, c, "xp", 900)
    assert level(party["p1"], c) == 3

    r = party["admin"].patch(f"/api/campaigns/{cid}", json={"progression": "milestone"})
    assert r.status_code == 200 and r.json()["progression"] == "milestone"
    assert level(party["p1"], c) == 1  # started at level 1, no milestones yet: XP no longer counts
    grant(party, c, "lvl", 2)
    grant(party, c, "xp", 5000)  # XP is still recorded, but doesn't move the level
    assert level(party["p1"], c) == 3
    rows = {r["character_id"]: r for r in party["dm"].get(f"/api/campaigns/{cid}/balances").json()}
    assert rows[c]["level"] == 3 and rows[c]["balances"]["lvl"] == 2

    party["admin"].patch(f"/api/campaigns/{cid}", json={"progression": "xp"})
    assert level(party["p1"], c) == 4  # 5900 XP

    assert party["admin"].patch(f"/api/campaigns/{cid}", json={"progression": "levels"}).status_code == 422


def test_milestone_start_level_comes_from_starting_xp(world):
    cid = world["cid"]
    world["admin"].patch(f"/api/campaigns/{cid}", json={"progression": "milestone"})
    ch = world["p1"].post(f"/api/campaigns/{cid}/characters", json={"name": "Vex"}).json()
    r = world["dm"].post(f"/api/characters/{ch['id']}/review", json={"decision": "approve", "starting_xp": 6500})
    assert r.json()["level"] == 5
    grant(world, ch["id"], "lvl", 20)
    assert level(world["p1"], ch["id"]) == 20  # capped


def test_signups_use_milestone_level(party):
    party["admin"].patch(f"/api/campaigns/{party['cid']}", json={"progression": "milestone"})
    a = create(party, level_min=2, level_max=4)
    assert signup(party, "p1", a["id"]).status_code == 409
    grant(party, party["p1c"], "lvl", 1)
    r = signup(party, "p1", a["id"])
    assert r.status_code == 201, r.text
    signups = party["dm"].get(f"/api/adventures/{a['id']}").json()["signups"]
    assert signups[0]["character_level"] == 2
