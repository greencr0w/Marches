"""Shops: stock, buying and selling through the ledger, and never spending the same coins twice."""

import uuid

from tests.test_economy import gold, grant, held, item
from tests.test_hubs import discover, hub
from tests.test_review_fixes import run_together


def shop(w, **kw):
    r = w["dm"].post(f"/api/campaigns/{w['cid']}/shops", json={"name": "The Gilded Flagon", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def stock(w, s, it, **kw):
    r = w["dm"].post(f"/api/shops/{s['id']}/stock", json={"item_id": it["id"], **kw})
    assert r.status_code == 201, r.text
    return next(x for x in r.json()["stock"] if x["item"]["id"] == it["id"])


def buy(w, who, s, line, qty=1, char=None, **kw):
    return w[who].post(f"/api/shops/{s['id']}/buy", json={
        "character_id": char or w[who + "c"], "stock_id": line["id"], "quantity": qty, **kw})


def sell(w, who, s, it, qty=1, **kw):
    return w[who].post(f"/api/shops/{s['id']}/sell", json={
        "character_id": w[who + "c"], "item_id": it["id"], "quantity": qty, **kw})


def test_shop_setup_and_visibility(party):
    cid = party["cid"]
    s = shop(party, keeper="Old Marta")
    hidden = shop(party, name="Back room", visible=False)
    assert party["p1"].post(f"/api/campaigns/{cid}/shops", json={"name": "x"}).status_code == 403
    assert [x["name"] for x in party["p1"].get(f"/api/campaigns/{cid}/shops").json()] == ["The Gilded Flagon"]
    assert party["p1"].get(f"/api/shops/{hidden['id']}").status_code == 404
    potion = item(party)
    line = stock(party, s, potion, stock=3)
    assert line["price"] == 50 and line["currency"] == "gp" and line["buy_back"] == 25
    assert party["dm"].post(f"/api/shops/{s['id']}/stock", json={"item_id": potion["id"]}).status_code == 409
    r = party["dm"].patch(f"/api/shop-stock/{line['id']}", json={"price": 40, "unlimited": True})
    assert r.json()["stock"][0]["price"] == 40 and r.json()["stock"][0]["stock"] is None
    assert party["p1"].patch(f"/api/shop-stock/{line['id']}", json={"price": 1}).status_code == 403


def test_buy_spends_gold_and_counts_stock(party):
    s = shop(party)
    potion = item(party)
    line = stock(party, s, potion, stock=3)
    grant(party, party["p1c"], coins={"gp": 120})
    r = buy(party, "p1", s, line, 2)
    assert r.status_code == 201, r.text
    assert r.json()["money"] == {"gp": -100} and r.json()["kind"] == "purchase"
    assert held(party["p1"], party["p1c"]) == {"Potion of Healing": 2}
    assert gold(party["p1"], party["p1c"]) == 20
    assert party["dm"].get(f"/api/shops/{s['id']}").json()["stock"][0]["stock"] == 1
    poor = buy(party, "p1", s, line, 1)
    assert poor.status_code == 409 and "doesn't have 50 gp" in poor.json()["detail"]
    # Not someone else's character; closed shops refuse.
    assert buy(party, "p2", s, line, 1, char=party["p1c"]).status_code == 404
    party["dm"].patch(f"/api/shops/{s['id']}", json={"is_open": False})
    assert buy(party, "p1", s, line).status_code == 409


def test_sell_to_shop(party):
    s = shop(party, sell_rate=40)
    potion = item(party)
    rope = item(party, "Rope", value=10)
    stock(party, s, potion, price=60)
    grant(party, party["p1c"], [(potion, 2), (rope, 1)])
    quotes = {q["item_id"]: q["price"] for q in party["p1"].get(
        f"/api/shops/{s['id']}/quotes?character_id={party['p1c']}").json()}
    assert quotes == {potion["id"]: 24, rope["id"]: 4}  # 40% of the shop's price, else of the listed value
    r = sell(party, "p1", s, potion, 2)
    assert r.status_code == 201, r.text
    assert gold(party["p1"], party["p1c"]) == 48
    assert held(party["p1"], party["p1c"]) == {"Rope": 1}
    assert sell(party, "p1", s, potion).status_code == 409  # none left
    party["dm"].patch(f"/api/shops/{s['id']}", json={"buys_items": False})
    assert sell(party, "p1", s, rope).status_code == 409


def test_reversing_a_purchase_refunds_and_restocks(party):
    s = shop(party)
    potion = item(party)
    line = stock(party, s, potion, stock=1)
    grant(party, party["p1c"], coins={"gp": 50})
    txn = buy(party, "p1", s, line).json()
    r = party["dm"].post(f"/api/economy/txns/{txn['id']}/reverse", json={"reason": "Shopkeeper was a mimic"})
    assert r.status_code == 201, r.text
    assert gold(party["p1"], party["p1c"]) == 50
    assert held(party["p1"], party["p1c"]) == {}
    assert party["dm"].get(f"/api/shops/{s['id']}").json()["stock"][0]["stock"] == 1


def test_double_click_buys_once(party):
    s = shop(party)
    potion = item(party)
    line = stock(party, s, potion)
    grant(party, party["p1c"], coins={"gp": 500})
    rid = str(uuid.uuid4())
    ids = run_together(*[lambda: buy(party, "p1", s, line, request_id=rid).json()["id"] for _ in range(4)])
    assert len(set(ids)) == 1
    assert gold(party["p1"], party["p1c"]) == 450


def test_simultaneous_purchases_never_overspend(party):
    """Six purchases at once with gold for two: exactly two go through."""
    s = shop(party)
    potion = item(party)
    line = stock(party, s, potion)
    grant(party, party["p1c"], coins={"gp": 100})
    codes = run_together(*[lambda: buy(party, "p1", s, line).status_code for _ in range(6)])
    assert sorted(codes) == [201, 201, 409, 409, 409, 409]
    assert gold(party["p1"], party["p1c"]) == 0
    assert held(party["p1"], party["p1c"]) == {"Potion of Healing": 2}


def test_simultaneous_buyers_never_oversell(party):
    """Four characters race for the last two in stock."""
    s = shop(party)
    sword = item(party, "Longsword +1", value=10)
    line = stock(party, s, sword, stock=2)
    for p in ("p1", "p2", "p3", "p4"):
        grant(party, party[p + "c"], coins={"gp": 10})
    codes = run_together(*[lambda p=p: buy(party, p, s, line).status_code for p in ("p1", "p2", "p3", "p4")])
    assert sorted(codes) == [201, 201, 409, 409]
    assert party["dm"].get(f"/api/shops/{s['id']}").json()["stock"][0]["stock"] == 0


def test_spend_and_transfer_race(party):
    """A purchase and a gold transfer at the same moment can't both spend the last coins."""
    s = shop(party)
    potion = item(party)
    line = stock(party, s, potion)
    grant(party, party["p1c"], coins={"gp": 50})
    codes = run_together(
        lambda: buy(party, "p1", s, line).status_code,
        lambda: party["p1"].post(f"/api/characters/{party['p1c']}/transfer", json={
            "to_character_id": party["p2c"], "currency": "gp", "amount": 50}).status_code,
    )
    assert sorted(codes) == [201, 409]
    assert gold(party["p1"], party["p1c"]) == 0


def test_hub_shops_appear_when_the_hub_is_found(party):
    h = hub(party)
    s = shop(party, hub_id=h["id"])
    assert s["hub_name"] == "Brindlemark"
    potion = item(party)
    line = stock(party, s, potion)
    grant(party, party["p1c"], coins={"gp": 50})
    assert party["p1"].get(f"/api/campaigns/{party['cid']}/shops").json() == []
    assert buy(party, "p1", s, line).status_code == 404
    discover(party, h["id"])
    names = [x["name"] for x in party["p1"].get(f"/api/campaigns/{party['cid']}/shops?hub_id={h['id']}").json()]
    assert names == ["The Gilded Flagon"]
    assert buy(party, "p1", s, line).status_code == 201
    # Moving it out of the hub, and an unknown hub
    assert party["dm"].patch(f"/api/shops/{s['id']}", json={"hub_id": None}).json()["hub_id"] is None
    assert party["dm"].patch(f"/api/shops/{s['id']}", json={"hub_id": str(uuid.uuid4())}).status_code == 422
