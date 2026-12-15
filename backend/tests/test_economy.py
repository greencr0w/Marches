"""Items, inventories, loot tables and reversals."""

import uuid

from tests.test_ledger import completed, ledger
from tests.test_review_fixes import run_together


def item(w, name="Potion of Healing", **kw):
    r = w["dm"].post(f"/api/campaigns/{w['cid']}/items", json={"name": name, "value": 50, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def inv(u, char_id):
    r = u.get(f"/api/characters/{char_id}/inventory")
    assert r.status_code == 200, r.text
    return r.json()


def held(u, char_id):
    return {h["item"]["name"]: h["quantity"] for h in inv(u, char_id)["holdings"]}


def grant(w, char_id, items=(), coins=None, **kw):
    return w["dm"].post(f"/api/characters/{char_id}/inventory/grant", json={
        "items": [{"item_id": i["id"], "quantity": q} for i, q in items], "currencies": coins or {},
        "reason": kw.pop("reason", "Treasure"), **kw})


def gold(u, char_id):
    return ledger(u, char_id)["balances"]["gp"]


# ---- catalogue ----------------------------------------------------------------


def test_catalogue_and_hidden_items(party):
    potion = item(party)
    secret = item(party, "Vorpal Sword", rarity="legendary", dm_only=True)
    assert party["p1"].post(f"/api/campaigns/{party['cid']}/items", json={"name": "x"}).status_code == 403
    names = [i["name"] for i in party["p1"].get(f"/api/campaigns/{party['cid']}/items").json()]
    assert names == ["Potion of Healing"]
    assert len(party["dm"].get(f"/api/campaigns/{party['cid']}/items").json()) == 2
    # A player holding a hidden item sees it in their own inventory.
    assert grant(party, party["p1c"], [(secret, 1)]).status_code == 201
    assert held(party["p1"], party["p1c"]) == {"Vorpal Sword": 1}
    # Items with history can only be archived.
    assert party["dm"].delete(f"/api/items/{secret['id']}").status_code == 409
    assert party["dm"].patch(f"/api/items/{secret['id']}", json={"archived": True}).status_code == 200
    assert party["dm"].delete(f"/api/items/{potion['id']}").status_code == 204
    assert party["dm"].get(f"/api/campaigns/{party['cid']}/items").json() == []
    assert len(party["dm"].get(f"/api/campaigns/{party['cid']}/items?archived=true").json()) == 1


def test_item_currency_must_exist(party):
    r = party["dm"].post(f"/api/campaigns/{party['cid']}/items", json={"name": "Gem", "value_currency": "nope"})
    assert r.status_code == 422
    assert item(party, "Gem", value_currency="gp")["value_currency"] == "gp"


# ---- inventory ----------------------------------------------------------------


def test_grant_items_and_coins_together(party):
    potion = item(party)
    r = grant(party, party["p1c"], [(potion, 3)], {"gp": 25})
    assert r.status_code == 201, r.text
    assert r.json()["money"] == {"gp": 25}
    assert held(party["p1"], party["p1c"]) == {"Potion of Healing": 3}
    assert gold(party["p1"], party["p1c"]) == 25
    # Other players see what it carries, but not where it came from.
    other = party["p2"].get(f"/api/characters/{party['p1c']}/inventory").json()
    assert [h["quantity"] for h in other["holdings"]] == [3] and other["history"] == []
    # Players can't hand themselves things.
    assert party["p1"].post(f"/api/characters/{party['p1c']}/inventory/grant",
                            json={"items": [], "currencies": {"gp": 5}, "reason": "x"}).status_code == 403
    # The owner gets a notification.
    texts = [n["text"] for n in party["p1"].get("/api/notifications").json()]
    assert any("3 × Potion of Healing" in t for t in texts)


def test_use_and_discard(party):
    potion = item(party, consumable=True)
    grant(party, party["p1c"], [(potion, 2)])
    use = party["p1"].post(f"/api/characters/{party['p1c']}/inventory/remove",
                           json={"item_id": potion["id"], "how": "used"})
    assert use.status_code == 201, use.text
    assert held(party["p1"], party["p1c"]) == {"Potion of Healing": 1}
    too_many = party["p1"].post(f"/api/characters/{party['p1c']}/inventory/remove",
                                json={"item_id": potion["id"], "quantity": 2, "how": "discarded"})
    assert too_many.status_code == 409
    # Only a DM can take things away, and must say why.
    assert party["p1"].post(f"/api/characters/{party['p1c']}/inventory/remove",
                            json={"item_id": potion["id"], "how": "removed", "reason": "x"}).status_code == 403
    assert party["dm"].post(f"/api/characters/{party['p1c']}/inventory/remove",
                            json={"item_id": potion["id"], "how": "removed"}).status_code == 422
    assert party["p2"].post(f"/api/characters/{party['p1c']}/inventory/remove",
                            json={"item_id": potion["id"]}).status_code == 404
    assert held(party["p1"], party["p1c"]) == {"Potion of Healing": 1}


def test_retried_request_is_answered_not_repeated(party):
    potion = item(party)
    rid = str(uuid.uuid4())
    a = grant(party, party["p1c"], [(potion, 1)], {"gp": 10}, request_id=rid)
    b = grant(party, party["p1c"], [(potion, 1)], {"gp": 10}, request_id=rid)
    assert a.status_code == b.status_code == 201
    assert a.json()["id"] == b.json()["id"]
    assert held(party["p1"], party["p1c"]) == {"Potion of Healing": 1}
    assert gold(party["p1"], party["p1c"]) == 10


def test_simultaneous_retries_write_once(party):
    potion = item(party)
    rid = str(uuid.uuid4())
    results = run_together(*[lambda: grant(party, party["p1c"], [(potion, 1)], request_id=rid).json()["id"]
                             for _ in range(4)])
    assert len(set(results)) == 1
    assert held(party["p1"], party["p1c"]) == {"Potion of Healing": 1}


def test_simultaneous_uses_never_go_below_zero(party):
    potion = item(party)
    grant(party, party["p1c"], [(potion, 2)])
    codes = run_together(*[lambda: party["p1"].post(
        f"/api/characters/{party['p1c']}/inventory/remove", json={"item_id": potion["id"]}).status_code
        for _ in range(5)])
    assert sorted(codes) == [201, 201, 409, 409, 409]
    assert held(party["p1"], party["p1c"]) == {}


# ---- reversals ------------------------------------------------------------------


def test_reverse_a_grant(party):
    potion = item(party)
    txn = grant(party, party["p1c"], [(potion, 2)], {"gp": 30}).json()
    assert party["p1"].post(f"/api/economy/txns/{txn['id']}/reverse", json={"reason": "x"}).status_code == 403
    r = party["dm"].post(f"/api/economy/txns/{txn['id']}/reverse", json={"reason": "Wrong character"})
    assert r.status_code == 201, r.text
    assert r.json()["money"] == {"gp": -30}
    assert held(party["p1"], party["p1c"]) == {}
    assert gold(party["p1"], party["p1c"]) == 0
    hist = inv(party["p1"], party["p1c"])["history"]
    assert [h["kind"] for h in hist] == ["reversal", "grant"] and hist[1]["reversed"]
    assert party["dm"].post(f"/api/economy/txns/{txn['id']}/reverse", json={"reason": "x"}).status_code == 409
    assert party["dm"].post(f"/api/economy/txns/{r.json()['id']}/reverse", json={"reason": "x"}).status_code == 409


def test_reversal_refused_when_items_are_gone(party):
    potion = item(party)
    txn = grant(party, party["p1c"], [(potion, 1)]).json()
    party["p1"].post(f"/api/characters/{party['p1c']}/inventory/remove", json={"item_id": potion["id"]})
    r = party["dm"].post(f"/api/economy/txns/{txn['id']}/reverse", json={"reason": "x"})
    assert r.status_code == 409 and "doesn't have" in r.json()["detail"]


def test_economy_coins_are_reversed_not_corrected(party):
    grant(party, party["p1c"], coins={"gp": 40})
    entry = ledger(party["dm"], party["p1c"])["entries"][0]
    assert entry["economy"] is True
    assert party["dm"].post(f"/api/ledger/{entry['id']}/correct",
                            json={"new_amount": 0, "reason": "x"}).status_code == 409


def test_simultaneous_reversals_apply_once(party):
    txn = grant(party, party["p1c"], coins={"gp": 40}).json()
    codes = run_together(*[lambda: party["dm"].post(f"/api/economy/txns/{txn['id']}/reverse",
                                                    json={"reason": "x"}).status_code for _ in range(3)])
    assert sorted(codes) == [201, 409, 409]
    assert gold(party["p1"], party["p1c"]) == 0


def test_loot_with_adventure_is_posted(party):
    a = completed(party)
    potion = item(party)
    r = grant(party, party["p1c"], [(potion, 1)], adventure_id=a["id"], loot=True, reason="Dragon hoard")
    assert r.status_code == 201
    assert r.json()["kind"] == "loot" and r.json()["adventure_id"] == a["id"]
    acts = party["dm"].get(f"/api/campaigns/{party['cid']}/economy/activity").json()
    assert acts[0]["summary"] == "Potion of Healing (Dragon hoard)"
    assert party["p1"].get(f"/api/campaigns/{party['cid']}/economy/activity").status_code == 403


# ---- loot tables ------------------------------------------------------------------


def test_loot_tables(party):
    potion = item(party)
    gem = item(party, "Gem", dm_only=True)
    cid = party["cid"]
    body = {"name": "Goblin pockets", "rolls": 3, "lines": [
        {"item_id": potion["id"], "weight": 1},
        {"item_id": gem["id"], "weight": 0},  # never picked
        {"currency": "gp", "min_qty": 2, "max_qty": 6, "always": True},
    ]}
    assert party["p1"].post(f"/api/campaigns/{cid}/loot-tables", json=body).status_code == 403
    t = party["dm"].post(f"/api/campaigns/{cid}/loot-tables", json=body)
    assert t.status_code == 201, t.text
    t = t.json()
    assert [ln["item_name"] for ln in t["lines"]] == ["Potion of Healing", "Gem", None]
    roll = party["dm"].post(f"/api/loot-tables/{t['id']}/roll").json()
    assert roll["items"] == [{"item_id": potion["id"], "quantity": 3}]
    assert 2 <= roll["currencies"]["gp"] <= 6
    bad = {"name": "x", "lines": [{"item_id": potion["id"], "currency": "gp"}]}
    assert party["dm"].post(f"/api/campaigns/{cid}/loot-tables", json=bad).status_code == 422
    body["lines"] = body["lines"][:1]
    assert len(party["dm"].put(f"/api/loot-tables/{t['id']}", json=body).json()["lines"]) == 1
    assert party["dm"].delete(f"/api/loot-tables/{t['id']}").status_code == 204


def test_owner_can_hide_inventory(party):
    potion = item(party)
    grant(party, party["p1c"], [(potion, 1)])
    r = party["p1"].patch(f"/api/characters/{party['p1c']}", json={"hidden_sections": ["inventory"]})
    assert r.status_code == 200 and r.json()["hidden_sections"] == ["inventory"]
    assert party["p2"].get(f"/api/characters/{party['p1c']}/inventory").status_code == 404
    assert held(party["dm"], party["p1c"]) == {"Potion of Healing": 1}  # DMs always see it
    assert held(party["p1"], party["p1c"]) == {"Potion of Healing": 1}
