from datetime import UTC, datetime

from sqlalchemy import text

from tests.test_adventures import create, signup


def completed(w, players=("p1", "p2")):
    a = create(w, max_players=4)
    for p in players:
        assert signup(w, p, a["id"]).status_code == 201
    assert w["dm"].post(f"/api/adventures/{a['id']}/complete", json={"attendance": {}}).status_code == 200
    return a


def ledger(u, char_id):
    r = u.get(f"/api/characters/{char_id}/ledger")
    assert r.status_code == 200, r.text
    return r.json()


def test_system_currencies_created(party):
    keys = [c["key"] for c in party["p1"].get(f"/api/campaigns/{party['cid']}/currencies").json()]
    assert keys == ["xp", "gp", "lvl"]


def test_distribute_rewards_levels_up(party):
    a = completed(party)
    r = party["dm"].post(f"/api/adventures/{a['id']}/rewards", json={
        "everyone": {"xp": 300, "gp": 25}, "per_character": {party["p1c"]: {"gp": 10}}})
    assert r.status_code == 201, r.text
    assert ledger(party["p1"], party["p1c"])["balances"] == {"xp": 300, "gp": 35, "lvl": 0}
    assert ledger(party["p2"], party["p2c"])["balances"] == {"xp": 300, "gp": 25, "lvl": 0}
    char = party["p1"].get(f"/api/characters/{party['p1c']}").json()
    assert char["xp"] == 300 and char["level"] == 2
    assert "rewards" in [n["kind"] for n in party["p1"].get("/api/notifications").json()]
    # Not attended -> refused; not completed -> refused; players can't hand out rewards
    bad = party["dm"].post(f"/api/adventures/{a['id']}/rewards", json={"per_character": {party["p3c"]: {"xp": 5}}})
    assert bad.status_code == 422
    b = create(party)
    assert party["dm"].post(f"/api/adventures/{b['id']}/rewards", json={"everyone": {"xp": 1}}).status_code == 409
    assert party["p1"].post(f"/api/adventures/{a['id']}/rewards", json={"everyone": {"xp": 1}}).status_code == 403
    assert party["dm"].post(f"/api/adventures/{a['id']}/rewards", json={"everyone": {"nope": 1}}).status_code == 422


def test_balances_are_private(party):
    assert party["p2"].get(f"/api/characters/{party['p1c']}/ledger").status_code == 404
    other = party["p2"].get(f"/api/characters/{party['p1c']}").json()
    assert other.get("balances") is None
    assert party["p1"].get(f"/api/characters/{party['p1c']}").json()["balances"] == {"xp": 0, "gp": 0, "lvl": 0}
    assert party["p1"].get(f"/api/campaigns/{party['cid']}/balances").status_code == 403
    rows = party["dm"].get(f"/api/campaigns/{party['cid']}/balances").json()
    assert {r["character_name"] for r in rows} == {"p1-hero", "p2-hero", "p3-hero", "p4-hero"}


def test_correction_instead_of_edit(party):
    e = party["dm"].post(f"/api/characters/{party['p1c']}/ledger",
                         json={"currency": "gp", "amount": 100, "reason": "Sold the idol"}).json()
    assert party["p1"].post(f"/api/characters/{party['p1c']}/ledger",
                            json={"currency": "gp", "amount": 5, "reason": "me"}).status_code == 403
    r = party["dm"].post(f"/api/ledger/{e['id']}/correct", json={"new_amount": 60, "reason": "Haggled down"})
    assert r.status_code == 201 and [x["amount"] for x in r.json()] == [-100, 60]
    data = ledger(party["p1"], party["p1c"])
    assert data["balances"]["gp"] == 60 and len(data["entries"]) == 3
    assert next(x for x in data["entries"] if x["id"] == e["id"])["corrected"] is True
    assert party["dm"].post(f"/api/ledger/{r.json()[0]['id']}/correct",
                            json={"new_amount": 0, "reason": "x"}).status_code == 409
    again = party["dm"].post(f"/api/ledger/{e['id']}/correct", json={"new_amount": 0, "reason": "x"})
    assert again.status_code == 409


def test_transfers(party):
    party["dm"].post(f"/api/characters/{party['p1c']}/ledger", json={"currency": "gp", "amount": 50, "reason": "loot"})
    p1 = party["p1"]
    url = f"/api/characters/{party['p1c']}/transfer"
    assert p1.post(url, json={"to_character_id": party["p2c"], "currency": "gp", "amount": 80}).status_code == 409
    assert p1.post(url, json={"to_character_id": party["p2c"], "currency": "xp", "amount": 1}).status_code == 422
    assert p1.post(url, json={"to_character_id": party["p1c"], "currency": "gp", "amount": 1}).status_code == 422
    r = p1.post(url, json={"to_character_id": party["p2c"], "currency": "gp", "amount": 20, "note": "rope"})
    assert r.status_code == 201, r.text
    assert ledger(p1, party["p1c"])["balances"]["gp"] == 30
    assert ledger(party["p2"], party["p2c"])["balances"]["gp"] == 20
    # Someone else's character can't be spent from
    assert party["p2"].post(url, json={"to_character_id": party["p2c"], "currency": "gp", "amount": 1}).status_code == 404
    # Transfers aren't corrected, they're reversed by a new transfer
    eid = r.json()[0]["id"]
    assert party["dm"].post(f"/api/ledger/{eid}/correct", json={"new_amount": 0, "reason": "x"}).status_code == 409


def test_custom_currency_and_resets(party, engine):
    admin, cid = party["admin"], party["cid"]
    r = admin.post(f"/api/campaigns/{cid}/currencies",
                   json={"key": "downtime", "name": "Downtime days", "reset_period": "weekly", "reset_to": 5,
                         "transferable": False})
    assert r.status_code == 201, r.text
    cur = r.json()
    assert party["dm"].post(f"/api/campaigns/{cid}/currencies", json={"key": "x", "name": "X"}).status_code == 403
    assert admin.post(f"/api/campaigns/{cid}/currencies", json={"key": "gp", "name": "Gold"}).status_code == 409
    xp_id = next(c["id"] for c in admin.get(f"/api/campaigns/{cid}/currencies").json() if c["key"] == "xp")
    assert admin.patch(f"/api/currencies/{xp_id}", json={"reset_period": "weekly"}).status_code == 409
    assert admin.delete(f"/api/currencies/{xp_id}").status_code == 409
    gp_id = next(c["id"] for c in admin.get(f"/api/campaigns/{cid}/currencies").json() if c["key"] == "gp")
    assert admin.post(f"/api/currencies/{gp_id}/reset").status_code == 409  # gold has no reset schedule

    # Manual reset sets everyone to 5
    party["dm"].post(f"/api/characters/{party['p1c']}/ledger",
                     json={"currency": "downtime", "amount": 2, "reason": "bonus"})
    assert admin.post(f"/api/currencies/{cur['id']}/reset").json()["entries"] == 4
    assert ledger(party["p1"], party["p1c"])["balances"]["downtime"] == 5
    # Not transferable
    assert party["p1"].post(f"/api/characters/{party['p1c']}/transfer", json={
        "to_character_id": party["p2c"], "currency": "downtime", "amount": 1}).status_code == 422

    # Scheduled reset: due once the stored reset is before this week's start, then not again
    from sqlalchemy.orm import Session

    import app.models  # noqa: F401
    from app.modules.ledger.service import apply_reset, due_resets

    with engine.begin() as conn:
        conn.execute(text("UPDATE currencies SET last_reset_at = now() - interval '8 days' WHERE key = 'downtime'"))
    party["dm"].post(f"/api/characters/{party['p2c']}/ledger",
                     json={"currency": "downtime", "amount": -3, "reason": "crafting"})
    with Session(engine) as db:
        due = due_resets(db, datetime.now(UTC))
        assert [c.key for c in due] == ["downtime"]
        assert apply_reset(db, due[0], None) == 1  # only p2 changed
        db.commit()
        assert due_resets(db, datetime.now(UTC)) == []
    assert ledger(party["p2"], party["p2c"])["balances"]["downtime"] == 5

    # A currency with history can't be deleted
    assert admin.delete(f"/api/currencies/{cur['id']}").status_code == 409
