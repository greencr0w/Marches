"""The world calendar: custom months, the in-world date, dates on sessions and timeline events."""

from tests.test_adventures import create, signup

CAL = {"months": [{"name": "Hammer", "days": 30}, {"name": "Midwinter", "days": 1}, {"name": "Thaw", "days": 30}],
       "weekdays": ["Oneday", "Twoday", "Threeday"], "era": "DR", "pace": "manual",
       "today": {"year": 1492, "month": 1, "day": 29}}


def test_calendar_setup_and_advance(party):
    admin, dm, p1 = party["admin"], party["dm"], party["p1"]
    url = f"/api/campaigns/{party['cid']}/world-calendar"
    got = p1.get(url).json()
    assert not got["configured"] and "earthlike" in got["presets"]
    assert dm.put(url, json=CAL).status_code == 403
    assert admin.put(url, json={**CAL, "today": {"year": 1, "month": 2, "day": 2}}).status_code == 422
    r = admin.put(url, json=CAL)
    assert r.status_code == 200, r.text
    cal = r.json()
    assert cal["today"]["month_name"] == "Hammer" and cal["today"]["day"] == 29 and cal["today"]["year"] == 1492
    assert cal["today_label"].endswith("29 Hammer, year 1492 DR")
    assert p1.post(f"{url}/advance", json={"days": 1}).status_code == 403
    # Single-day months (festivals) are named on their own.
    cal = dm.post(f"{url}/advance", json={"days": 2}).json()
    assert cal["today_label"].endswith("Midwinter, year 1492 DR") and "1 Midwinter" not in cal["today_label"]
    cal = dm.post(f"{url}/advance", json={"days": 31}).json()
    assert cal["today"]["year"] == 1493 and cal["today"]["month_name"] == "Hammer" and cal["today"]["day"] == 1
    cal = dm.post(f"{url}/advance", json={"to": {"year": 1492, "month": 3, "day": 5}}).json()
    assert cal["today"]["month_name"] == "Thaw" and cal["today"]["day"] == 5


def test_sessions_get_world_dates(party):
    admin, dm = party["admin"], party["dm"]
    url = f"/api/campaigns/{party['cid']}/world-calendar"
    admin.put(url, json=CAL)
    a = create(party)
    signup(party, "p1", a["id"])
    r = dm.post(f"/api/adventures/{a['id']}/complete", json={"world_days": 3})
    assert r.status_code == 200, r.text
    assert r.json()["world_date"].endswith("29 Hammer, year 1492 DR")
    assert party["p1"].get(f"/api/adventures/{a['id']}/summary").json()["world_date"] == r.json()["world_date"]
    # The session took three days, so the world moved on.
    assert dm.get(url).json()["today_label"].endswith("1 Thaw, year 1492 DR")
    # Real pace: a world day per real day, and logged sessions get the date they happened on.
    admin.put(url, json={**CAL, "pace": "real"})
    logged = dm.post(f"/api/campaigns/{party['cid']}/adventures/log",
                     json={"title": "Old raid", "starts_at_local": "2000-01-01T19:00", "character_ids": []}).json()
    today = dm.get(url).json()["today_day"]
    assert 0 < logged["world_day"] < today and today - logged["world_day"] > 9000  # about 27 years earlier


def test_timeline_events_with_calendar_days(party):
    admin, dm = party["admin"], party["dm"]
    admin.put(f"/api/campaigns/{party['cid']}/world-calendar", json=CAL)
    r = dm.post(f"/api/campaigns/{party['cid']}/wiki", json={
        "title": "Year of Storms", "page_type": "timeline", "visibility": "players",
        "events": [{"title": "The keep falls", "day": 30 * 1491 + 3}, {"title": "Old tale", "date": "Long ago"}]})
    assert r.status_code == 201, r.text
    ev = r.json()["events"]
    assert ev[0]["day"] == 30 * 1491 + 3 and ev[0]["day_label"] and ev[1]["day_label"] is None
