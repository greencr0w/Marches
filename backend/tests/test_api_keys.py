"""API keys for outside tools: one member, one campaign, read-only unless the rewards scope."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import text


def K(w):
    return f"/api/campaigns/{w['cid']}/api-keys"


def tool(token):
    from app.main import app

    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {token}"
    return c


def test_read_key_sees_what_its_member_sees(party):
    p1, dm = party["p1"], party["dm"]
    r = p1.post(K(party), json={"name": "My spreadsheet"})
    assert r.status_code == 201, r.text
    key = r.json()
    assert key["token"].startswith("mk_") and key["scopes"] == ["read"] and key["prefix"] == key["token"][:10]
    assert "token" not in p1.get(K(party)).json()[0]

    t = tool(key["token"])
    chars = t.get(f"/api/campaigns/{party['cid']}/characters")
    assert chars.status_code == 200 and {c["name"] for c in chars.json()} >= {"p1-hero", "p2-hero"}
    assert t.get(f"/api/characters/{party['p1c']}").json()["balances"] is not None  # own character
    assert t.get(f"/api/characters/{party['p2c']}").json()["balances"] is None  # someone else's
    # Writes, account routes and other campaigns are off limits.
    assert t.patch(f"/api/characters/{party['p1c']}", json={"name": "x"}).status_code == 403
    assert t.post(f"/api/characters/{party['p1c']}/ledger", json={"currency": "xp", "amount": 1,
                                                                   "reason": "x"}).status_code == 403
    assert t.get("/api/auth/me").status_code == 403
    assert t.get("/api/campaigns").status_code == 403
    assert t.get("/api/notifications").status_code == 403
    assert t.get(K(party)).status_code == 403
    other = party["admin"].post("/api/campaigns", json={"name": "Elsewhere"}).json()
    party["p1"].post("/api/campaigns/join", json={"code": other["join_code"]})
    assert p1.get(f"/api/campaigns/{other['id']}").status_code == 200
    assert t.get(f"/api/campaigns/{other['id']}").status_code == 404

    # Cookies alongside a key don't widen it, and a bad key is not a fallback to the session.
    p1.c.headers["Authorization"] = "Bearer mk_nonsense"
    assert p1.get(f"/api/campaigns/{party['cid']}").status_code == 401
    del p1.c.headers["Authorization"]
    assert p1.get(K(party)).json()[0]["last_used_at"] is not None
    assert dm.get(K(party)).json() == []  # only admins see other members' keys


def test_rewards_scope_is_for_dms_and_only_rewards(party):
    p1, dm = party["p1"], party["dm"]
    assert p1.post(K(party), json={"name": "x", "scopes": ["rewards"]}).status_code == 403
    key = dm.post(K(party), json={"name": "XP bot", "scopes": ["rewards"]}).json()
    assert key["scopes"] == ["read", "rewards"]
    t = tool(key["token"])
    r = t.post(f"/api/characters/{party['p1c']}/ledger", json={"currency": "xp", "amount": 300, "reason": "Bot"})
    assert r.status_code == 201, r.text
    assert dm.get(f"/api/characters/{party['p1c']}").json()["xp"] == 300
    assert t.post(f"/api/campaigns/{party['cid']}/wiki", json={"title": "Nope"}).status_code == 403

    # If the DM stops being a DM, the key can't award any more (it acts as them).
    party["admin"].patch(f"/api/campaigns/{party['cid']}/members/{dm.user['id']}", json={"role": "player"})
    r = t.post(f"/api/characters/{party['p1c']}/ledger", json={"currency": "xp", "amount": 1, "reason": "Bot"})
    assert r.status_code in (403, 404)
    assert dm.get(f"/api/characters/{party['p1c']}").json()["xp"] == 300


def test_revoke_and_expiry(party, engine):
    p1, admin = party["p1"], party["admin"]
    a = p1.post(K(party), json={"name": "A"}).json()
    b = p1.post(K(party), json={"name": "B", "expires_in_days": 30}).json()
    assert {k["name"] for k in admin.get(K(party)).json()} == {"A", "B"}
    assert party["p2"].delete(f"/api/api-keys/{a['id']}").status_code == 404
    assert admin.delete(f"/api/api-keys/{a['id']}").json()["revoked_at"]
    assert tool(a["token"]).get(f"/api/campaigns/{party['cid']}").status_code == 401

    assert tool(b["token"]).get(f"/api/campaigns/{party['cid']}").status_code == 200
    with engine.begin() as conn:
        conn.execute(text("UPDATE api_keys SET expires_at = :t WHERE id = :i"),
                     {"t": datetime.now(UTC) - timedelta(minutes=1), "i": b["id"]})
    assert tool(b["token"]).get(f"/api/campaigns/{party['cid']}").status_code == 401
