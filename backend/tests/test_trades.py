"""Player-to-player trades: offered by one side, accepted by the other, all-or-nothing."""

from tests.test_economy import gold, grant, held, item
from tests.test_review_fixes import run_together


def offer(w, who, to, give=None, get=None, **kw):
    return w[who].post(f"/api/characters/{w[who + 'c']}/trades", json={
        "to_character_id": w[to + "c"], "give": give or {}, "get": get or {}, **kw})


def items(*pairs):
    return {"items": [{"item_id": i["id"], "quantity": q} for i, q in pairs]}


def test_trade_items_for_gold(party):
    sword = item(party, "Longsword +1")
    grant(party, party["p1c"], [(sword, 1)])
    grant(party, party["p2c"], coins={"gp": 300})
    r = offer(party, "p1", "p2", give=items((sword, 1)), get={"currencies": {"gp": 250}}, message="Fair price")
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["status"] == "pending" and t["can_cancel"] and not t["can_accept"]
    # Nothing has moved yet.
    assert held(party["p1"], party["p1c"]) == {"Longsword +1": 1}
    theirs = party["p2"].get(f"/api/campaigns/{party['cid']}/trades").json()
    assert [x["id"] for x in theirs] == [t["id"]] and theirs[0]["can_accept"]
    assert party["p3"].get(f"/api/campaigns/{party['cid']}/trades").json() == []
    assert party["p1"].post(f"/api/trades/{t['id']}/accept").status_code == 403
    assert party["p3"].post(f"/api/trades/{t['id']}/accept").status_code == 404
    done = party["p2"].post(f"/api/trades/{t['id']}/accept")
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "accepted"
    assert held(party["p2"], party["p2c"]) == {"Longsword +1": 1}
    assert held(party["p1"], party["p1c"]) == {}
    assert gold(party["p1"], party["p1c"]) == 250 and gold(party["p2"], party["p2c"]) == 50
    assert party["p2"].post(f"/api/trades/{t['id']}/accept").status_code == 409
    # Both histories show it.
    assert party["p1"].get(f"/api/characters/{party['p1c']}/inventory").json()["history"][0]["kind"] == "trade"


def test_accept_fails_if_promised_goods_are_gone(party):
    gem = item(party, "Gem")
    grant(party, party["p1c"], [(gem, 1)])
    t = offer(party, "p1", "p2", give=items((gem, 1))).json()
    party["p1"].post(f"/api/characters/{party['p1c']}/inventory/remove", json={"item_id": gem["id"]})
    r = party["p2"].post(f"/api/trades/{t['id']}/accept")
    assert r.status_code == 409 and "doesn't have" in r.json()["detail"]
    assert held(party["p2"], party["p2c"]) == {}
    # Still pending: the offerer can withdraw it.
    assert party["p1"].post(f"/api/trades/{t['id']}/cancel").json()["status"] == "cancelled"


def test_decline_and_cancel_rules(party):
    t = offer(party, "p1", "p2", get={"currencies": {"gp": 5}}).json()
    assert party["p1"].post(f"/api/trades/{t['id']}/decline").status_code == 403
    assert party["p2"].post(f"/api/trades/{t['id']}/cancel").status_code == 403
    assert party["p2"].post(f"/api/trades/{t['id']}/decline").json()["status"] == "declined"
    assert party["p1"].post(f"/api/trades/{t['id']}/cancel").status_code == 409


def test_offer_validation(party):
    gem = item(party, "Gem")
    assert offer(party, "p1", "p2").status_code == 422  # nothing offered or asked
    assert offer(party, "p1", "p1", get={"currencies": {"gp": 1}}).status_code == 422
    assert offer(party, "p1", "p2", give={"currencies": {"xp": 100}}).status_code == 422
    assert offer(party, "p1", "p2", give={"items": [{"item_id": gem["id"], "quantity": 1}] * 2}).status_code == 422
    assert party["p2"].post(f"/api/characters/{party['p1c']}/trades", json={
        "to_character_id": party["p3c"], "give": {"currencies": {"gp": 1}}}).status_code == 404


def test_dm_can_reverse_a_trade(party):
    gem = item(party, "Gem")
    grant(party, party["p1c"], [(gem, 1)])
    t = offer(party, "p1", "p2", give=items((gem, 1))).json()
    t = party["p2"].post(f"/api/trades/{t['id']}/accept").json()
    r = party["dm"].post(f"/api/economy/txns/{t['txn_id']}/reverse", json={"reason": "Charmed into it"})
    assert r.status_code == 201, r.text
    assert held(party["p1"], party["p1c"]) == {"Gem": 1} and held(party["p2"], party["p2c"]) == {}
    assert party["dm"].get(f"/api/campaigns/{party['cid']}/trades").json()[0]["reversed"] is True


def test_one_item_promised_twice_goes_once(party):
    """Two offers of the same gem, accepted at the same moment: only one goes through."""
    gem = item(party, "Gem")
    grant(party, party["p1c"], [(gem, 1)])
    a = offer(party, "p1", "p2", give=items((gem, 1))).json()
    b = offer(party, "p1", "p3", give=items((gem, 1))).json()
    codes = run_together(lambda: party["p2"].post(f"/api/trades/{a['id']}/accept").status_code,
                         lambda: party["p3"].post(f"/api/trades/{b['id']}/accept").status_code)
    assert sorted(codes) == [200, 409]
    assert held(party["p2"], party["p2c"]) | held(party["p3"], party["p3c"]) == {"Gem": 1}


def test_accept_and_cancel_race(party):
    grant(party, party["p1c"], coins={"gp": 10})
    t = offer(party, "p1", "p2", give={"currencies": {"gp": 10}}).json()
    codes = run_together(lambda: party["p2"].post(f"/api/trades/{t['id']}/accept").status_code,
                         lambda: party["p1"].post(f"/api/trades/{t['id']}/cancel").status_code)
    assert sorted(codes) == [200, 409]
    assert gold(party["p1"], party["p1c"]) + gold(party["p2"], party["p2c"]) == 10


def test_crossing_trades_do_not_deadlock(party):
    """p1→p2 and p2→p1 accepted together lock the same two characters; both finish."""
    grant(party, party["p1c"], coins={"gp": 10})
    grant(party, party["p2c"], coins={"gp": 10})
    a = offer(party, "p1", "p2", give={"currencies": {"gp": 10}}).json()
    b = offer(party, "p2", "p1", give={"currencies": {"gp": 10}}).json()
    codes = run_together(lambda: party["p2"].post(f"/api/trades/{a['id']}/accept").status_code,
                         lambda: party["p1"].post(f"/api/trades/{b['id']}/accept").status_code)
    assert codes == [200, 200]
    assert gold(party["p1"], party["p1c"]) == 10 and gold(party["p2"], party["p2c"]) == 10
