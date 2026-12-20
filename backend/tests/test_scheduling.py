"""Calendar feeds, repeating adventures and time polls."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import text

from tests.test_adventures import create, future, notes, signup


def test_calendar_feeds(party, make_user):
    dm, p1, _p2 = party["dm"], party["p1"], party["p2"]
    a = create(party, title="Ruins, Beneath; Blackwater", summary="Line one\nLine two " + "x" * 200)
    b = create(party, title="Unsigned trip", starts_at_local=future(days=5))
    draft = create(party, title="Secret draft", publish="draft")
    assert signup(party, "p1", a["id"]).status_code == 201

    cal = p1.get("/api/me/calendar").json()
    assert cal["url"].endswith(".ics") and party["cid"] in cal["campaign_urls"]
    path = cal["url"].split("http://testserver")[1]
    anon = make_user("stranger")  # the feed needs no sign-in; the token is the key
    r = anon.get(path)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    body = r.text
    assert "BEGIN:VCALENDAR" in body and "\r\n" in body
    assert f"UID:{a['id']}@marches" in body and "Ruins\\, Beneath\\; Blackwater" in body
    assert all(len(line.encode()) <= 75 for line in body.split("\r\n"))
    assert b["id"] not in body and draft["id"] not in body
    # The DM's own feed has what they run.
    dm_body = dm.get(dm.get("/api/me/calendar").json()["url"].split("http://testserver")[1]).text
    assert a["id"] in dm_body and b["id"] in dm_body and draft["id"] not in dm_body

    # The campaign feed lists every adventure the player can see, never drafts.
    camp = anon.get(cal["campaign_urls"][party["cid"]].split("http://testserver")[1]).text
    assert a["id"] in camp and b["id"] in camp and draft["id"] not in camp

    # Cancelled adventures stay so calendars drop them.
    dm.post(f"/api/adventures/{a['id']}/cancel", json={"reason": "ill"})
    assert "STATUS:CANCELLED" in anon.get(path).text

    # Resetting the address kills the old one; an API key can't read the address.
    new = p1.post("/api/me/calendar/reset").json()
    assert new["url"] != cal["url"] and anon.get(path).status_code == 404
    key = p1.post(f"/api/campaigns/{party['cid']}/api-keys", json={"name": "bot"}).json()["token"]
    assert anon.get("/api/me/calendar", headers={"Authorization": f"Bearer {key}"}).status_code == 403

    # Someone who leaves the campaign loses its feed.
    other = new["campaign_urls"][party["cid"]].split("http://testserver")[1]
    assert anon.get(other).status_code == 200
    party["admin"].delete(f"/api/campaigns/{party['cid']}/members/{p1.user['id']}")
    assert anon.get(other).status_code == 404


def _local(days, hour=19, minute=30):
    d = datetime.now(ZoneInfo("Europe/London")) + timedelta(days=days)
    return d.replace(hour=hour, minute=minute, second=0, microsecond=0)


def test_series_creates_next_adventures(party, engine):
    dm, p1 = party["dm"], party["p1"]
    first = _local(2)
    a = create(party, title="Weekly delve", starts_at_local=first.strftime("%Y-%m-%dT%H:%M"), tags=["weekly"])
    assert p1.post(f"/api/adventures/{a['id']}/series", json={}).status_code == 403
    r = dm.post(f"/api/adventures/{a['id']}/series", json={"every_weeks": 1, "post_days_before": 10, "max_occurrences": 3})
    assert r.status_code == 201, r.text
    s = r.json()
    # Next week's copy is within 10 days, so it is posted straight away; the one after waits.
    assert s["created_count"] == 2 and s["weekday"] == first.weekday() and s["time_local"] == "19:30"
    advs = [x for x in p1.get(f"/api/campaigns/{party['cid']}/adventures").json() if x["title"] == "Weekly delve"]
    assert len(advs) == 2 and all(x["series_id"] == s["id"] for x in advs)
    second = max(advs, key=lambda x: x["starts_at"])
    assert second["starts_at_local"] == (first + timedelta(weeks=1)).strftime("%Y-%m-%dT%H:%M")
    assert second["state"] == "open" and second["tags"] == ["weekly"]
    assert dm.post(f"/api/adventures/{a['id']}/series", json={}).status_code == 409

    # Edits to the latest carry forward; skipping a date jumps over it.
    dm.patch(f"/api/adventures/{second['id']}", json={"title": "Weekly delve II"})
    skip = (first + timedelta(weeks=2)).date().isoformat()
    r = dm.patch(f"/api/series/{s['id']}", json={"skip_dates": [skip], "post_days_before": 30})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["created_count"] == 3 and s["title"] == "Weekly delve II"
    third = dm.get(f"/api/adventures/{s['latest_adventure_id']}").json()
    assert third["starts_at_local"] == (first + timedelta(weeks=3)).strftime("%Y-%m-%dT%H:%M")
    # max_occurrences reached: the series ends by itself the next time it runs.
    dm.get(f"/api/campaigns/{party['cid']}/adventures")
    assert dm.get(f"/api/campaigns/{party['cid']}/series").json() == []
    assert dm.get(f"/api/campaigns/{party['cid']}/series?include_ended=true").json()[0]["ended"]


def test_series_stop_and_rules(party):
    dm = party["dm"]
    nodate = create(party, title="Whenever", starts_at_local=None, publish="draft")
    assert dm.post(f"/api/adventures/{nodate['id']}/series", json={}).status_code == 422
    a = create(party, title="Fortnightly", starts_at_local=_local(1).strftime("%Y-%m-%dT%H:%M"))
    s = dm.post(f"/api/adventures/{a['id']}/series", json={"every_weeks": 2, "post_days_before": 3}).json()
    assert s["created_count"] == 1 and len(s["next_local"]) == 6
    assert s["next_local"][0] == (_local(1) + timedelta(weeks=2)).strftime("%Y-%m-%dT%H:%M")
    assert party["p1"].get(f"/api/campaigns/{party['cid']}/series").status_code == 403
    r = dm.delete(f"/api/series/{s['id']}").json()
    assert r["ended"] and r["next_local"] == []
    assert dm.patch(f"/api/series/{s['id']}", json={"paused": True}).status_code == 409


def test_time_poll(party):
    dm, p1, p2, p3 = party["dm"], party["p1"], party["p2"], party["p3"]
    draft = create(party, title="Secret lair of the lich", starts_at_local=None, publish="draft")
    opts = [future(days=d) for d in (4, 5, 6)]
    assert p1.post(f"/api/adventures/{draft['id']}/time-poll", json={"options_local": opts}).status_code == 403
    r = dm.post(f"/api/adventures/{draft['id']}/time-poll",
                json={"options_local": opts, "title": "A dungeon delve", "note": "About four hours"})
    assert r.status_code == 201, r.text
    poll = r.json()
    assert poll["title"] == "A dungeon delve" and len(poll["options"]) == 3 and poll["voting_open"]
    assert "poll.new" in notes(p1)
    # Players see the poll, not the draft behind it.
    polls = p1.get(f"/api/campaigns/{party['cid']}/time-polls").json()
    assert [p["title"] for p in polls] == ["A dungeon delve"] and not polls[0]["can_manage"]
    assert p1.get(f"/api/adventures/{draft['id']}").status_code == 404

    assert p1.put(f"/api/time-polls/{poll['id']}/vote", json={"choices": [0, 2]}).status_code == 200
    p1.put(f"/api/time-polls/{poll['id']}/vote", json={"choices": [1, 2]})  # changes their answer
    p2.put(f"/api/time-polls/{poll['id']}/vote", json={"choices": [2]})
    p3.put(f"/api/time-polls/{poll['id']}/vote", json={"choices": []})
    assert p2.put(f"/api/time-polls/{poll['id']}/vote", json={"choices": [7]}).status_code == 422
    got = dm.get(f"/api/time-polls/{poll['id']}").json()
    assert [o["votes"] for o in got["options"]] == [0, 1, 2] and got["respondents"] == 3
    assert got["options"][2]["voters"] == ["player1", "player2"]
    assert p1.get(f"/api/time-polls/{poll['id']}").json()["my_choices"] == [1, 2]

    assert p1.post(f"/api/time-polls/{poll['id']}/close", json={"choice": 2}).status_code == 403
    r = dm.post(f"/api/time-polls/{poll['id']}/close", json={"choice": 2})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "closed" and r.json()["chosen"] == 2
    adv = p1.get(f"/api/adventures/{draft['id']}").json()
    assert adv["state"] == "open" and adv["starts_at_local"] == opts[2]
    assert "poll.closed" in notes(p1) and "poll.closed" in notes(p3)
    assert p1.put(f"/api/time-polls/{poll['id']}/vote", json={"choices": [0]}).status_code == 409
    # Posted adventures can't be polled again.
    assert dm.post(f"/api/adventures/{draft['id']}/time-poll", json={"options_local": opts}).status_code == 409


def test_time_poll_rules(party, engine):
    dm = party["dm"]
    draft = create(party, title="Later", starts_at_local=None, publish="draft")
    past = (datetime.now(UTC) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
    assert dm.post(f"/api/adventures/{draft['id']}/time-poll", json={"options_local": [past, future()]}).status_code == 422
    assert dm.post(f"/api/adventures/{draft['id']}/time-poll", json={"options_local": [future(), future()]}).status_code == 422
    first = dm.post(f"/api/adventures/{draft['id']}/time-poll", json={"options_local": [future(4), future(5)]}).json()
    second = dm.post(f"/api/adventures/{draft['id']}/time-poll", json={"options_local": [future(6), future(7)]}).json()
    assert dm.get(f"/api/time-polls/{first['id']}").json()["status"] == "cancelled"
    # Closing without publishing just sets the time.
    dm.post(f"/api/time-polls/{second['id']}/close", json={"choice": 0, "publish": False})
    assert dm.get(f"/api/adventures/{draft['id']}").json()["state"] == "draft"
    third = dm.post(f"/api/adventures/{draft['id']}/time-poll", json={"options_local": [future(8), future(9)]}).json()
    with engine.begin() as conn:
        conn.execute(text("UPDATE time_polls SET closes_at = now() - interval '1 minute'"))
    r = party["p1"].put(f"/api/time-polls/{third['id']}/vote", json={"choices": [0]})
    assert r.status_code == 409 and not dm.get(f"/api/time-polls/{third['id']}").json()["voting_open"]
