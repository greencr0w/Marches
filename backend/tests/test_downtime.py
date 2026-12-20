"""Downtime activities and crafting: costs, inputs, outputs, DM approval, all or nothing."""

from tests.test_adventures import notes
from tests.test_economy import gold, grant, held, item


def add_downtime_currency(w):
    r = w["admin"].post(f"/api/campaigns/{w['cid']}/currencies", json={"key": "dt", "name": "Downtime days"})
    assert r.status_code == 201, r.text


def activity(w, **kw):
    r = w["dm"].post(f"/api/campaigns/{w['cid']}/downtime-activities", json={"name": "Research", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def ask(w, who, act, **kw):
    return w[who].post(f"/api/campaigns/{w['cid']}/downtime",
                       json={"activity_id": act["id"], "character_id": w[who + "c"], **kw})


def test_crafting_without_approval(party):
    add_downtime_currency(party)
    herb = item(party, "Healing herb", value=1)
    potion = item(party)
    recipe = activity(party, name="Brew a healing potion", kind="craft", costs={"dt": 2, "gp": 10},
                      inputs=[{"item_id": herb["id"], "quantity": 3}], outputs=[{"item_id": potion["id"], "quantity": 1}],
                      needs_approval=False)
    assert recipe["inputs"][0]["name"] == "Healing herb"
    assert party["p1"].post(f"/api/campaigns/{party['cid']}/downtime-activities", json={"name": "x"}).status_code == 403
    assert party["dm"].post(f"/api/campaigns/{party['cid']}/downtime-activities",
                            json={"name": "x", "kind": "craft"}).status_code == 422
    assert party["dm"].post(f"/api/campaigns/{party['cid']}/downtime-activities",
                            json={"name": "x", "costs": {"nope": 1}}).status_code == 422

    grant(party, party["p1c"], [(herb, 7)], coins={"gp": 25, "dt": 4})
    r = ask(party, "p1", recipe, times=2)
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "done" and "2 × Potion of Healing" in r.json()["txn_summary"]
    assert held(party["p1"], party["p1c"]) == {"Healing herb": 1, "Potion of Healing": 2}
    assert gold(party["p1"], party["p1c"]) == 5
    # Not enough herbs (or days) for another: nothing changes.
    r = ask(party, "p1", recipe)
    assert r.status_code == 409 and "Healing herb" in r.json()["detail"]
    assert held(party["p1"], party["p1c"]) == {"Healing herb": 1, "Potion of Healing": 2}
    assert [x["status"] for x in party["p1"].get(f"/api/campaigns/{party['cid']}/downtime").json()] == ["done"]


def test_activity_with_dm_approval(party):
    add_downtime_currency(party)
    gem = item(party, "Moonstone", value=100)
    carouse = activity(party, name="Carousing", costs={"dt": 5, "gp": 50})
    grant(party, party["p1c"], coins={"gp": 60, "dt": 5})
    r = ask(party, "p1", carouse, note="At the Gilded Flagon")
    assert r.status_code == 201 and r.json()["status"] == "pending"
    req = r.json()
    assert "downtime.request" in notes(party["dm"])
    assert ask(party, "p2", carouse, character_id=party["p1c"]).status_code == 422
    assert party["p2"].post(f"/api/downtime/{req['id']}/decide", json={"decision": "approve"}).status_code == 404
    assert party["p2"].get(f"/api/campaigns/{party['cid']}/downtime").json() == []

    r = party["dm"].post(f"/api/downtime/{req['id']}/decide", json={
        "decision": "approve", "result": "You win a moonstone at cards, and make an enemy.",
        "extra_items": [{"item_id": gem["id"], "quantity": 1}], "extra_coins": {"gp": 5}})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "done" and r.json()["result"].startswith("You win")
    assert held(party["p1"], party["p1c"]) == {"Moonstone": 1}
    assert gold(party["p1"], party["p1c"]) == 15
    assert "downtime.done" in notes(party["p1"])
    assert party["dm"].post(f"/api/downtime/{req['id']}/decide", json={"decision": "reject"}).status_code == 409

    # Players can withdraw while it waits; rejections cost nothing.
    req2 = ask(party, "p1", carouse).json()
    assert party["p1"].delete(f"/api/downtime/{req2['id']}").json()["status"] == "withdrawn"
    req3 = ask(party, "p1", carouse).json()
    r = party["dm"].post(f"/api/downtime/{req3['id']}/decide", json={"decision": "reject", "result": "Not this week"})
    assert r.json()["status"] == "rejected" and gold(party["p1"], party["p1c"]) == 15
    # Approving something they can't afford is refused.
    req4 = ask(party, "p1", carouse).json()
    r = party["dm"].post(f"/api/downtime/{req4['id']}/decide", json={"decision": "approve"})
    assert r.status_code == 409


def test_downtime_reversal(party):
    potion = item(party)
    act = activity(party, name="Scavenge", outputs=[{"item_id": potion["id"], "quantity": 1}], needs_approval=False)
    req = ask(party, "p1", act).json()
    assert req["status"] == "done" and held(party["p1"], party["p1c"]) == {"Potion of Healing": 1}
    txn = next(t for t in party["dm"].get(f"/api/campaigns/{party['cid']}/economy/activity").json()
               if t["kind"] == "downtime")
    assert txn["summary"].startswith("Scavenge")
    r = party["dm"].post(f"/api/economy/txns/{txn['id']}/reverse", json={"reason": "Oops"})
    assert r.status_code in (200, 201), r.text
    assert held(party["p1"], party["p1c"]) == {}


def test_tradesmen_need_the_character_in_their_hub(party):
    from tests.test_hubs import discover, hub

    w = party
    town, other = hub(w, name="Brindlemark"), hub(w, name="Saltmere")
    presets = w["p1"].get("/api/tradesman-presets").json()
    assert {"smith", "alchemist", "sage", "tavern"} <= {p["key"] for p in presets}
    r = w["dm"].post(f"/api/campaigns/{w['cid']}/tradesmen", json={"hub_id": town["id"], "name": "Old Maud", "preset": "alchemist"})
    assert r.status_code == 201, r.text
    maud = r.json()
    assert maud["trade"] == "Alchemist" and maud["hub_name"] == "Brindlemark"
    assert w["p1"].post(f"/api/campaigns/{w['cid']}/tradesmen", json={"hub_id": town["id"], "name": "x"}).status_code == 403
    acts = w["dm"].get(f"/api/campaigns/{w['cid']}/downtime-activities").json()
    brew = next(a for a in acts if a["name"] == "Brew a potion of healing")
    assert brew["tradesman_name"] == "Old Maud" and brew["hub_name"] == "Brindlemark" and brew["cooldown_days"] == 7
    assert brew["costs"] == {"gp": 25}
    # Undiscovered hub: players don't see the tradesman or their work.
    assert w["p1"].get(f"/api/campaigns/{w['cid']}/tradesmen").json() == []
    assert all(a["tradesman_id"] is None for a in w["p1"].get(f"/api/campaigns/{w['cid']}/downtime-activities").json())
    discover(w, town["id"])
    assert [t["name"] for t in w["p1"].get(f"/api/campaigns/{w['cid']}/tradesmen").json()] == ["Old Maud"]

    # Where the character is staying: players pick known hubs only.
    loc = f"/api/characters/{w['p1c']}/location"
    assert w["p1"].put(loc, json={"hub_id": other["id"]}).status_code == 422
    assert w["p2"].put(loc, json={"hub_id": town["id"]}).status_code == 404
    r = ask(w, "p1", brew)
    assert r.status_code == 409 and "Brindlemark" in r.json()["detail"]
    r = w["p1"].put(loc, json={"hub_id": town["id"]})
    assert r.status_code == 200 and r.json()["location_hub_name"] == "Brindlemark"
    assert ask(w, "p1", brew).status_code == 201
    r = ask(w, "p1", brew)
    assert r.status_code == 409 and "again from" in r.json()["detail"]  # a week's cooldown
    # Moving away: Maud's work is out of reach; the DM can move a character anywhere.
    assert w["dm"].put(loc, json={"hub_id": other["id"]}).status_code == 200
    assert w["p1"].get(f"/api/characters/{w['p1c']}").json()["location_hub_name"] is None  # Saltmere is unknown to them
    # Deleting a tradesman takes their activities with them.
    assert w["dm"].delete(f"/api/tradesmen/{maud['id']}").status_code == 204
    assert all(a["tradesman_id"] is None for a in w["dm"].get(f"/api/campaigns/{w['cid']}/downtime-activities").json())
