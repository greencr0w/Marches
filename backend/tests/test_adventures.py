from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text


@pytest.fixture
def party(world, make_user):
    """world + auto-approved characters for p1, p2 and two more players."""
    admin = world["admin"]
    admin.patch(f"/api/campaigns/{world['cid']}", json={"char_auto_approve": True, "timezone": "Europe/London"})
    for name in ("p3", "p4"):
        u = make_user(name)
        code = admin.get(f"/api/campaigns/{world['cid']}").json()["join_code"]
        u.post("/api/campaigns/join", json={"code": code})
        world[name] = u
    for p in ("p1", "p2", "p3", "p4"):
        c = world[p].post(f"/api/campaigns/{world['cid']}/characters", json={"name": f"{p}-hero"}).json()
        world[p + "c"] = c["id"]
    return world


def future(days=3, hour=19):
    d = datetime.now(UTC) + timedelta(days=days)
    return d.strftime(f"%Y-%m-%dT{hour:02d}:30")


def create(w, **kw):
    body = {"title": "Ruins Beneath Blackwater", "starts_at_local": future(), "max_players": 2, "min_players": 1,
            "publish": "now", **kw}
    r = w["dm"].post(f"/api/campaigns/{w['cid']}/adventures", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def signup(w, p, adv_id):
    return w[p].post(f"/api/adventures/{adv_id}/signups", json={"character_id": w[p + "c"]})


def statuses(w, adv_id):
    return {s["character_name"]: s["status"] for s in w["dm"].get(f"/api/adventures/{adv_id}").json()["signups"]}


def notes(u):
    return [n["kind"] for n in u.get("/api/notifications").json()]


def test_timezone_round_trip(party):
    a = create(party, starts_at_local="2027-07-01T19:30")
    assert a["starts_at_local"] == "2027-07-01T19:30" and a["timezone"] == "Europe/London"
    assert a["starts_at"].startswith("2027-07-01T18:30")  # BST is UTC+1


def test_waitlist_auto_promotion(party):
    a = create(party)
    for p in ("p1", "p2", "p3", "p4"):
        assert signup(party, p, a["id"]).status_code == 201
    st = statuses(party, a["id"])
    assert st == {"p1-hero": "confirmed", "p2-hero": "confirmed", "p3-hero": "waitlisted", "p4-hero": "waitlisted"}
    detail = party["p3"].get(f"/api/adventures/{a['id']}").json()
    assert detail["state"] == "full" and detail["my_signup"]["waitlist_position"] == 1

    mine = party["p1"].get(f"/api/adventures/{a['id']}").json()["my_signup"]
    party["p1"].delete(f"/api/signups/{mine['id']}")
    assert statuses(party, a["id"])["p3-hero"] == "confirmed"
    assert "signup.promoted" in notes(party["p3"])

    # Raising the seat count promotes the rest
    party["dm"].patch(f"/api/adventures/{a['id']}", json={"max_players": 3})
    assert statuses(party, a["id"])["p4-hero"] == "confirmed"


def test_fewest_recent_policy(party):
    party["admin"].patch(f"/api/campaigns/{party['cid']}", json={"waitlist_policy": "fewest_recent"})
    # p3 played recently; p4 never has
    r = party["dm"].post(f"/api/campaigns/{party['cid']}/adventures/log", json={
        "title": "Earlier session", "starts_at_local": (datetime.now(UTC) - timedelta(days=5)).strftime("%Y-%m-%dT%H:%M"),
        "character_ids": [party["p3c"]]})
    assert r.status_code == 201 and r.json()["status"] == "completed"
    a = create(party, max_players=1)
    for p in ("p1", "p3", "p4"):
        signup(party, p, a["id"])
    mine = party["p1"].get(f"/api/adventures/{a['id']}").json()["my_signup"]
    party["p1"].delete(f"/api/signups/{mine['id']}")
    assert statuses(party, a["id"])["p4-hero"] == "confirmed"  # p4 jumped p3 despite signing up later

    fair = {s["character_name"]: s["fairness"] for s in party["dm"].get(f"/api/adventures/{a['id']}").json()["signups"]}
    assert fair["p3-hero"]["sessions_30d"] == 1 and fair["p4-hero"]["new_player"] is True
    assert party["p3"].get(f"/api/adventures/{a['id']}").json()["signups"][0]["fairness"] is None  # DM-only


def test_approval_mode(party):
    a = create(party, signup_mode="approval", max_players=1)
    signup(party, "p1", a["id"])
    signup(party, "p2", a["id"])
    assert set(statuses(party, a["id"]).values()) == {"pending"}
    assert "signup.pending" in notes(party["dm"])
    sid = {s["character_name"]: s["id"] for s in party["dm"].get(f"/api/adventures/{a['id']}").json()["signups"]}
    assert party["p1"].post(f"/api/signups/{sid['p1-hero']}/decide", json={"decision": "approve"}).status_code == 403
    party["dm"].post(f"/api/signups/{sid['p1-hero']}/decide", json={"decision": "approve"})
    party["dm"].post(f"/api/signups/{sid['p2-hero']}/decide", json={"decision": "approve"})
    assert statuses(party, a["id"]) == {"p1-hero": "confirmed", "p2-hero": "waitlisted"}


def test_signup_rules(party, make_user):
    a = create(party, level_min=5, level_max=7)
    assert signup(party, "p1", a["id"]).status_code == 409  # level 1
    b = create(party)
    assert signup(party, "p1", b["id"]).status_code == 201
    assert signup(party, "p1", b["id"]).status_code == 409  # twice
    # Someone else's character
    r = party["p2"].post(f"/api/adventures/{b['id']}/signups", json={"character_id": party["p1c"]})
    assert r.status_code == 422
    # Overlapping adventure for the same character
    c = create(party, title="Same night", starts_at_local=None)
    party["dm"].patch(f"/api/adventures/{c['id']}", json={"starts_at_local": future()})
    assert signup(party, "p1", c["id"]).status_code == 409
    # Drafts are hidden from players and closed to signups
    d = create(party, publish="draft")
    assert party["p1"].get(f"/api/adventures/{d['id']}").status_code == 404
    assert d["id"] not in [x["id"] for x in party["p1"].get(f"/api/campaigns/{party['cid']}/adventures").json()]


def test_only_owner_dm_or_admin_manages(party, make_user):
    a = create(party)
    other_dm = party["p4"]
    party["admin"].patch(f"/api/campaigns/{party['cid']}/members/{other_dm.user['id']}", json={"role": "dm"})
    assert other_dm.patch(f"/api/adventures/{a['id']}", json={"title": "Mine now"}).status_code == 403
    assert party["admin"].patch(f"/api/adventures/{a['id']}", json={"title": "Admin edit"}).status_code == 200


def test_scheduled_publish(party, engine):
    a = create(party, publish="schedule", publish_at_local=future(days=1))
    assert a["state"] == "scheduled"
    assert party["p1"].get(f"/api/adventures/{a['id']}").status_code == 404
    with engine.begin() as conn:
        conn.execute(text("UPDATE adventures SET publish_at = now() - interval '1 minute' WHERE id = :id"), {"id": a["id"]})
    assert party["p1"].get(f"/api/adventures/{a['id']}").json()["state"] == "open"


def test_complete_cancel_clone(party):
    a = create(party)
    signup(party, "p1", a["id"])
    signup(party, "p2", a["id"])
    signup(party, "p3", a["id"])
    sid = {s["character_name"]: s["id"] for s in party["dm"].get(f"/api/adventures/{a['id']}").json()["signups"]}
    r = party["dm"].post(f"/api/adventures/{a['id']}/complete", json={"attendance": {sid["p2-hero"]: "no_show"}})
    assert r.json()["status"] == "completed"
    assert statuses(party, a["id"]) == {"p1-hero": "attended", "p2-hero": "no_show"}  # waitlisted p3 dropped

    b = create(party)
    signup(party, "p4", b["id"])
    party["dm"].post(f"/api/adventures/{b['id']}/cancel", json={"reason": "DM is ill"})
    assert "adventure.cancelled" in notes(party["p4"])

    c = party["dm"].post(f"/api/adventures/{a['id']}/clone").json()
    assert c["state"] == "draft" and c["title"] == a["title"] and c["starts_at"] is None


def test_vtt_link_only_for_participants(party):
    a = create(party, vtt_url="https://foundry.example/join")
    assert party["p1"].get(f"/api/adventures/{a['id']}").json()["vtt_url"] == ""
    signup(party, "p1", a["id"])
    assert party["p1"].get(f"/api/adventures/{a['id']}").json()["vtt_url"] == "https://foundry.example/join"


def test_availability_heatmap(party):
    party["p1"].put(f"/api/campaigns/{party['cid']}/availability", json={"slots": [19, 20, 43]})
    r = party["p2"].put(f"/api/campaigns/{party['cid']}/availability", json={"slots": [20]}).json()
    assert r["heatmap"][20] == 2 and r["heatmap"][19] == 1 and r["respondents"] == 2 and r["mine"] == [20]
    assert party["p2"].put(f"/api/campaigns/{party['cid']}/availability", json={"slots": [999]}).status_code == 422


def test_notifications_mark_read(party):
    a = create(party)
    signup(party, "p1", a["id"])
    p1 = party["p1"]
    assert all(n["read_at"] is None for n in p1.get("/api/notifications").json())
    p1.post("/api/notifications/read", json={})
    assert all(n["read_at"] for n in p1.get("/api/notifications").json())
