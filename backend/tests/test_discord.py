import os
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.test_adventures import create, signup

TOKEN = os.environ["BOT_API_TOKEN"]
GUILD, FORUM, CHARS, REWARDS, PING = "111111111111111111", "222222222222222222", "333333333333333333", \
    "444444444444444444", "555555555555555555"
ROLES = {"player": "666666666666666661", "dm": "666666666666666662", "admin": "666666666666666663"}


class Bot:
    def __init__(self):
        from app.main import app

        self.c = TestClient(app)
        self.c.headers["Authorization"] = f"Bot {TOKEN}"

    def get(self, path, as_=None, **kw):
        return self.c.get(path, headers={"X-Discord-User": as_} if as_ else {}, **kw)

    def post(self, path, as_=None, **kw):
        return self.c.post(path, headers={"X-Discord-User": as_} if as_ else {}, **kw)

    def outbox(self):
        r = self.get("/api/bot/outbox")
        assert r.status_code == 200, r.text
        return r.json()

    def ack(self, notifications=(), items=()):
        r = self.post("/api/bot/outbox/ack", json={"notifications": list(notifications), "items": list(items)})
        assert r.status_code == 204, r.text


def link_discord(engine, api, discord_id):
    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET discord_id = :d WHERE id = :u"), {"d": discord_id, "u": api.user["id"]})


@pytest.fixture
def linked(party, engine):
    """party + a Discord server linked, and Discord ids for the DM and players."""
    r = party["admin"].put(f"/api/campaigns/{party['cid']}/discord", json={
        "guild_id": GUILD, "adventure_forum_id": FORUM, "character_forum_id": CHARS,
        "rewards_channel_id": REWARDS, "ping_role_id": PING, "events": True, "role_map": ROLES})
    assert r.status_code == 200, r.text
    for i, who in enumerate(("dm", "p1", "p2", "p3", "p4"), start=1):
        did = f"90000000000000000{i}"
        link_discord(engine, party[who], did)
        party[who + "_did"] = did
    party["bot"] = Bot()
    return party


def test_bot_endpoints_need_the_token(engine):
    from app.main import app

    c = TestClient(app)
    assert c.get("/api/bot/config").status_code == 404
    assert c.get("/api/bot/config", headers={"Authorization": "Bot wrong-token-wrong-token-wrong-token"}).status_code == 404
    assert Bot().get("/api/bot/config").status_code == 200


def test_settings_admin_only_and_one_guild_per_campaign(linked):
    assert linked["dm"].get(f"/api/campaigns/{linked['cid']}/discord").status_code == 403
    s = linked["admin"].get(f"/api/campaigns/{linked['cid']}/discord").json()
    assert s["guild_id"] == GUILD and s["bot_enabled"] is True and s["role_map"]["dm"] == ROLES["dm"]
    other = linked["admin"].post("/api/campaigns", json={"name": "Elsewhere"}).json()
    r = linked["admin"].put(f"/api/campaigns/{other['id']}/discord", json={"guild_id": GUILD})
    assert r.status_code == 409
    bad = linked["admin"].put(f"/api/campaigns/{other['id']}/discord", json={"guild_id": "not-a-number"})
    assert bad.status_code == 422
    cfg = linked["bot"].get("/api/bot/config").json()
    assert [c["guild_id"] for c in cfg["campaigns"]] == [GUILD]


def test_forum_post_lifecycle(linked):
    bot = linked["bot"]
    items = bot.outbox()["items"]
    assert [i["action"] for i in items] == ["sync"]
    bot.ack(items=[{"id": items[0]["id"], "ok": True}])

    start = (datetime.now(UTC) + timedelta(days=3)).strftime("%Y-%m-%dT19:30")
    a = create(linked, starts_at_local=start)
    item = bot.outbox()["items"][0]
    assert item["action"] == "upsert" and item["forum_id"] == FORUM and item["thread_id"] is None
    assert item["ping_role_id"] == PING and a["title"] in item["thread_name"]
    assert "<t:" in item["content"] and f"<@{linked['dm_did']}>" in item["content"]
    assert [b["custom_id"] for b in item["buttons"]] == [f"m:signup:{a['id']}", f"m:withdraw:{a['id']}"]
    assert item["event"]["name"] == a["title"]
    # Already handed out: nothing more until something changes
    assert bot.outbox()["items"] == []
    bot.ack(items=[{"id": item["id"], "ok": True, "thread_id": "777777777777777777", "event_id": "888888888888888888"}])

    signup(linked, "p1", a["id"])
    signup(linked, "p2", a["id"])
    signup(linked, "p3", a["id"])  # waitlisted (2 seats)
    items = bot.outbox()["items"]
    assert len(items) == 1  # three signups, one edit
    upd = items[0]
    assert upd["thread_id"] == "777777777777777777" and upd["ping_role_id"] is None
    assert upd["thread_name"].startswith("[Full]") and "1 on the waitlist" in upd["content"]
    assert upd["buttons"][0]["label"] == "Join waitlist"
    bot.ack(items=[{"id": upd["id"], "ok": False, "error": "Discord said no"}])
    retry = bot.outbox()["items"]
    assert retry[0]["id"] == upd["id"]  # failed items come back
    bot.ack(items=[{"id": upd["id"], "ok": True}])

    linked["dm"].post(f"/api/adventures/{a['id']}/cancel", json={"reason": "Storm"})
    last = bot.outbox()["items"][0]
    assert last["archive"] is True and last["buttons"] == [] and last["event"] == {"delete": True}
    bot.ack(items=[{"id": last["id"], "ok": True, "event_id": ""}])


def test_drafts_are_not_posted(linked):
    bot = linked["bot"]
    bot.ack(items=[{"id": i["id"], "ok": True} for i in bot.outbox()["items"]])
    create(linked, publish="draft")
    assert [i["action"] for i in bot.outbox()["items"]] == ["skip"]


def test_signup_dm_with_buttons_and_acting_as_the_dm(linked):
    bot = linked["bot"]
    a = create(linked, signup_mode="approval")
    assert signup(linked, "p1", a["id"]).status_code == 201
    notes = [n for n in bot.outbox()["notifications"] if n["kind"] == "signup.pending"]
    assert len(notes) == 1 and notes[0]["discord_id"] == linked["dm_did"]
    approve = notes[0]["buttons"][0]["custom_id"]
    _, _, sid, decision = approve.split(":")
    assert decision == "approve" and notes[0]["url"].startswith("http://testserver/c/")
    # A player can't decide; the DM can, through the bot
    assert bot.post(f"/api/signups/{sid}/decide", as_=linked["p2_did"], json={"decision": "approve"}).status_code in (403, 404)
    r = bot.post(f"/api/signups/{sid}/decide", as_=linked["dm_did"], json={"decision": "approve"})
    assert r.status_code == 200, r.text
    bot.ack(notifications=[n["id"] for n in bot.outbox()["notifications"]])
    assert bot.outbox()["notifications"] == []


def test_bot_acting_as_a_user_is_limited(linked):
    bot = linked["bot"]
    cid = linked["cid"]
    assert bot.get("/api/campaigns", as_=linked["p1_did"]).status_code == 200
    assert bot.get("/api/campaigns", as_="123456789012345678").status_code == 401  # not in Marches
    assert bot.c.patch(f"/api/campaigns/{cid}", headers={"X-Discord-User": linked["p1_did"]},
                       json={"name": "x"}).status_code == 403
    assert bot.get("/api/auth/me", as_=linked["p1_did"]).status_code == 401
    # Signing up and withdrawing through the bot
    a = create(linked)
    r = bot.post(f"/api/adventures/{a['id']}/signups", as_=linked["p1_did"], json={"character_id": linked["p1c"]})
    assert r.status_code == 201, r.text
    mine = bot.get(f"/api/bot/campaigns/{cid}/signups", params={"discord_id": linked["p1_did"]}).json()
    assert mine[0]["title"] == a["title"]
    assert bot.c.delete(f"/api/signups/{mine[0]['signup_id']}",
                        headers={"X-Discord-User": linked["p1_did"]}).status_code == 200


def test_role_sync(linked):
    bot = linked["bot"]
    bot.ack(items=[{"id": i["id"], "ok": True} for i in bot.outbox()["items"]])
    members = {m["discord_id"]: m for m in bot.get(f"/api/bot/campaigns/{linked['cid']}/members").json()}
    assert members[linked["dm_did"]]["add"] == sorted([ROLES["player"], ROLES["dm"]])
    assert members[linked["p1_did"]]["add"] == [ROLES["player"]]
    assert sorted(members[linked["p1_did"]]["remove"]) == sorted([ROLES["dm"], ROLES["admin"]])

    linked["admin"].patch(f"/api/campaigns/{linked['cid']}/members/{linked['p1'].user['id']}", json={"role": "dm"})
    item = bot.outbox()["items"][0]
    assert item["action"] == "roles" and item["discord_id"] == linked["p1_did"] and ROLES["dm"] in item["add"]
    bot.ack(items=[{"id": item["id"], "ok": True}])
    linked["admin"].delete(f"/api/campaigns/{linked['cid']}/members/{linked['p2'].user['id']}")
    item = bot.outbox()["items"][0]
    assert item["add"] == [] and len(item["remove"]) == 3


def test_reminders(linked, engine):
    from app.modules.adventures.service import send_reminders

    a = create(linked)
    signup(linked, "p1", a["id"])
    with engine.begin() as conn:
        conn.execute(text("UPDATE adventures SET starts_at = now() + interval '20 minutes' WHERE id = :i"),
                     {"i": a["id"]})
    with Session(engine) as db:
        assert send_reminders(db) == 1
        assert send_reminders(db) == 0
    for who in ("p1", "dm"):
        kinds = [n["kind"] for n in linked[who].get("/api/notifications").json()]
        assert "adventure.reminder" in kinds
    assert "adventure.reminder" not in [n["kind"] for n in linked["p2"].get("/api/notifications").json()]


def test_opt_in_new_adventure_alerts(linked):
    p2, cid = linked["p2"], linked["cid"]
    s = p2.put(f"/api/campaigns/{cid}/my-settings", json={"notify_new_adventures": True, "discord_dms": False}).json()
    assert s == {"notify_new_adventures": True, "discord_dms": False, "has_discord": True, "discord_enabled": False}
    create(linked, level_min=1, level_max=4, title="Low road")
    create(linked, level_min=5, level_max=10, title="High road")
    texts = [n["text"] for n in p2.get("/api/notifications").json() if n["kind"] == "adventure.new"]
    assert len(texts) == 1 and "Low road" in texts[0]
    assert not [n for n in linked["p1"].get("/api/notifications").json() if n["kind"] == "adventure.new"]
    # p2 turned Discord DMs off
    assert all(n["discord_id"] != linked["p2_did"] for n in linked["bot"].outbox()["notifications"])


def test_rewards_post(linked):
    bot = linked["bot"]
    a = create(linked, max_players=4)
    signup(linked, "p1", a["id"])
    linked["dm"].post(f"/api/adventures/{a['id']}/complete", json={"attendance": {}})
    bot.ack(items=[{"id": i["id"], "ok": True} for i in bot.outbox()["items"]])
    linked["dm"].post(f"/api/adventures/{a['id']}/rewards", json={"everyone": {"xp": 300, "gp": 10}})
    posts = [i for i in bot.outbox()["items"] if i["action"] == "post"]
    assert len(posts) == 1 and posts[0]["channel_id"] == REWARDS
    assert "p1-hero" in posts[0]["content"] and f"<@{linked['p1_did']}>" in posts[0]["content"]


def test_character_threads(world, engine):
    admin, cid = world["admin"], world["cid"]
    admin.put(f"/api/campaigns/{cid}/discord", json={"guild_id": GUILD, "character_forum_id": CHARS})
    bot = Bot()
    bot.ack(items=[{"id": i["id"], "ok": True} for i in bot.outbox()["items"]])
    c = world["p1"].post(f"/api/campaigns/{cid}/characters", json={"name": "Aria", "char_class": "Wizard"}).json()
    item = bot.outbox()["items"][0]
    assert item["forum_id"] == CHARS and item["thread_name"] == "Aria · Waiting for approval" and not item["archive"]
    bot.ack(items=[{"id": item["id"], "ok": True, "thread_id": "999999999999999999"}])
    world["dm"].post(f"/api/characters/{c['id']}/review", json={"decision": "approve"})
    item = bot.outbox()["items"][0]
    assert item["thread_id"] == "999999999999999999" and item["thread_name"] == "Aria · Approved" and item["archive"]
    # Characters made by a DM (already approved) get no thread
    bot.ack(items=[{"id": item["id"], "ok": True}])
    world["dm"].post(f"/api/campaigns/{cid}/characters", json={"name": "Old Tom", "is_placeholder": True})
    assert [i["action"] for i in bot.outbox()["items"]] == ["skip"]


def test_partial_failure_keeps_the_new_thread(linked):
    """The post was created but the event step failed: the retry must edit that post, not make another."""
    bot = linked["bot"]
    bot.ack(items=[{"id": i["id"], "ok": True} for i in bot.outbox()["items"]])
    a = create(linked, starts_at_local=(datetime.now(UTC) + timedelta(days=3)).strftime("%Y-%m-%dT19:30"))
    item = bot.outbox()["items"][0]
    bot.ack(items=[{"id": item["id"], "ok": False, "error": "event refused", "thread_id": "777777777777777777"}])
    retry = bot.outbox()["items"][0]
    assert retry["id"] == item["id"] and retry["thread_id"] == "777777777777777777"
    assert a["id"] in retry["link"]


def test_dms_are_handed_out_once(linked):
    bot = linked["bot"]
    a = create(linked, signup_mode="approval")
    signup(linked, "p1", a["id"])
    first = [n for n in bot.outbox()["notifications"] if n["kind"] == "signup.pending"]
    assert len(first) == 1
    # No acknowledgement arrives (the bot crashed, or a second bot polls): still not sent again.
    assert not [n for n in bot.outbox()["notifications"] if n["kind"] == "signup.pending"]


def test_hidden_biography_stays_out_of_discord(world):
    admin, cid = world["admin"], world["cid"]
    admin.put(f"/api/campaigns/{cid}/discord", json={"guild_id": GUILD, "character_forum_id": CHARS})
    bot = Bot()
    bot.ack(items=[{"id": i["id"], "ok": True} for i in bot.outbox()["items"]])
    c = world["p1"].post(f"/api/campaigns/{cid}/characters", json={"name": "Aria", "biography": "Runaway princess"}).json()
    item = bot.outbox()["items"][0]
    assert "Runaway princess" in item["content"]
    bot.ack(items=[{"id": item["id"], "ok": True, "thread_id": "999999999999999999"}])
    world["p1"].patch(f"/api/characters/{c['id']}", json={"hidden_sections": ["biography"]})
    item = bot.outbox()["items"][0]
    assert "Runaway princess" not in item["content"]


def _role_change(linked, did, added=(), removed=()):
    r = linked["bot"].post(f"/api/bot/guilds/{GUILD}/role-change",
                           json={"discord_id": did, "added": list(added), "removed": list(removed)})
    assert r.status_code == 200, r.text
    return r.json()["result"]


def _role_of(linked, who):
    members = linked["admin"].get(f"/api/campaigns/{linked['cid']}/members").json()
    return next(m["role"] for m in members if m["user_id"] == linked[who].user["id"])


def test_dm_role_given_in_discord(linked):
    assert _role_change(linked, linked["p1_did"], added=[PING]) == "ignored"
    assert _role_change(linked, linked["p1_did"], added=[ROLES["dm"]]) == "changed"
    assert _role_of(linked, "p1") == "dm"
    # The bot then syncs the player role too, and its own change comes back as a no-op.
    assert any(i["action"] == "roles" and i["discord_id"] == linked["p1_did"] for i in linked["bot"].outbox()["items"])
    assert _role_change(linked, linked["p1_did"], added=[ROLES["dm"]]) == "unchanged"
    assert _role_change(linked, linked["p1_did"], removed=[ROLES["dm"]]) == "changed"
    assert _role_of(linked, "p1") == "player"


def test_discord_never_grants_or_removes_admin(linked, engine):
    assert _role_change(linked, linked["p1_did"], added=[ROLES["admin"]]) == "ignored"
    assert _role_of(linked, "p1") == "player"
    link_discord(engine, linked["admin"], "900000000000000009")
    assert _role_change(linked, "900000000000000009", removed=[ROLES["dm"]]) == "unchanged"
    assert _role_change(linked, "900000000000000009", added=[ROLES["dm"]]) == "unchanged"
    assert _role_of(linked, "admin") == "admin"


def test_dm_role_before_joining_applies_on_join(linked, make_user, engine):
    did = "900000000000000077"
    assert _role_change(linked, did, added=[ROLES["dm"]]) == "pending"
    # Saving Discord settings keeps the pending grant.
    s = linked["admin"].get(f"/api/campaigns/{linked['cid']}/discord").json()
    linked["admin"].put(f"/api/campaigns/{linked['cid']}/discord",
                        json={k: v for k, v in s.items() if k not in ("bot_enabled", "invite_url")})
    newbie = make_user("newbie")
    link_discord(engine, newbie, did)
    code = linked["admin"].get(f"/api/campaigns/{linked['cid']}").json()["join_code"]
    r = newbie.post("/api/campaigns/join", json={"code": code})
    assert r.status_code == 200 and r.json()["my_role"] == "dm", r.text
