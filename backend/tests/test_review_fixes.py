"""Regression tests for the problems found in the December 2026 review."""

import io
import threading
from datetime import timedelta

from PIL import Image
from sqlalchemy import text

from tests.test_adventures import create, notes, signup, statuses


def run_together(*calls):
    """Start every call at the same moment, the way a crowd of players hits a new adventure."""
    results = [None] * len(calls)
    gate = threading.Barrier(len(calls))

    def go(i):
        gate.wait()
        results[i] = calls[i]()

    threads = [threading.Thread(target=go, args=(i,)) for i in range(len(calls))]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return results


# ---- seats --------------------------------------------------------------------


def test_simultaneous_signups_never_overbook(party):
    a = create(party, max_players=2)
    results = run_together(*[lambda p=p: signup(party, p, a["id"]).status_code for p in ("p1", "p2", "p3", "p4")])
    assert results == [201] * 4
    adv = party["dm"].get(f"/api/adventures/{a['id']}").json()
    assert adv["confirmed"] == 2 and adv["waitlisted"] == 2


def test_waitlist_skips_players_who_can_no_longer_go(party):
    a = create(party, max_players=1)
    for p in ("p1", "p2", "p3"):
        signup(party, p, a["id"])
    # p2's character retires while waiting; p3 is still keen.
    assert party["dm"].post(f"/api/characters/{party['p2c']}/status", json={"status": "retired"}).status_code == 200
    mine = party["p1"].get(f"/api/adventures/{a['id']}").json()["my_signup"]
    assert party["p1"].delete(f"/api/signups/{mine['id']}").status_code == 200
    s = statuses(party, a["id"])
    assert s["p3-hero"] == "confirmed" and "p2-hero" not in s
    assert "signup.removed" in notes(party["p2"])


def test_removing_a_member_frees_their_seat(party):
    a = create(party, max_players=1)
    signup(party, "p1", a["id"])
    signup(party, "p2", a["id"])
    r = party["admin"].delete(f"/api/campaigns/{party['cid']}/members/{party['p1'].user['id']}")
    assert r.status_code == 204
    assert statuses(party, a["id"]) == {"p2-hero": "confirmed"}


def test_cannot_lower_seats_below_confirmed(party):
    a = create(party, max_players=3)
    for p in ("p1", "p2", "p3"):
        signup(party, p, a["id"])
    r = party["dm"].patch(f"/api/adventures/{a['id']}", json={"max_players": 2})
    assert r.status_code == 409
    assert party["dm"].patch(f"/api/adventures/{a['id']}", json={"max_players": 4}).status_code == 200


def test_switching_to_auto_seats_pending_signups(party):
    a = create(party, signup_mode="approval", max_players=1)
    signup(party, "p1", a["id"])
    signup(party, "p2", a["id"])
    assert set(statuses(party, a["id"]).values()) == {"pending"}
    party["dm"].patch(f"/api/adventures/{a['id']}", json={"signup_mode": "auto"})
    assert statuses(party, a["id"]) == {"p1-hero": "confirmed", "p2-hero": "waitlisted"}


def test_list_filters_apply_before_the_limit(party):
    for i in range(3):
        create(party, title=f"Plain {i}")
    create(party, title="Tagged", tags=["horror"])
    r = party["dm"].get(f"/api/campaigns/{party['cid']}/adventures", params={"tag": "horror", "limit": 1})
    assert [a["title"] for a in r.json()] == ["Tagged"]
    full = create(party, title="Tiny", max_players=1)
    signup(party, "p1", full["id"])
    r = party["dm"].get(f"/api/campaigns/{party['cid']}/adventures", params={"state_filter": "full", "limit": 1})
    assert [a["title"] for a in r.json()] == ["Tiny"]


def test_logging_a_session_for_another_dm_needs_admin(party):
    body = {"title": "Old one", "starts_at_local": "2026-01-01T19:00", "character_ids": [party["p1c"]],
            "dm_id": party["p1"].user["id"]}
    r = party["dm"].post(f"/api/campaigns/{party['cid']}/adventures/log", json=body)
    assert r.status_code == 403
    r = party["admin"].post(f"/api/campaigns/{party['cid']}/adventures/log", json=body)
    assert r.status_code == 422  # p1 isn't a DM


# ---- ledger -------------------------------------------------------------------


def test_double_clicked_correction_applies_once(party):
    dm, c = party["dm"], party["p1c"]
    e = dm.post(f"/api/characters/{c}/ledger", json={"currency": "gp", "amount": 100, "reason": "loot"}).json()
    codes = run_together(*[lambda: dm.post(f"/api/ledger/{e['id']}/correct",
                                           json={"new_amount": 50, "reason": "typo"}).status_code] * 2)
    assert sorted(codes) == [201, 409]
    assert dm.get(f"/api/characters/{c}/ledger").json()["balances"]["gp"] == 50
    assert "ledger.correct" in notes(party["p1"])


def test_double_clicked_adjustment_is_refused(party):
    dm, c = party["dm"], party["p1c"]
    body = {"currency": "gp", "amount": 10, "reason": "found a purse"}
    assert dm.post(f"/api/characters/{c}/ledger", json=body).status_code == 201
    assert dm.post(f"/api/characters/{c}/ledger", json=body).status_code == 409


# ---- uploads ------------------------------------------------------------------


def jpeg_with_gps() -> bytes:
    img = Image.new("RGB", (8, 8), "red")
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"  # Make
    exif[0x8825] = {2: (51.0, 30.0, 0.0)}  # GPS IFD: latitude
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    return buf.getvalue()


def test_uploads_are_stripped_of_exif(world):
    data = jpeg_with_gps()
    assert Image.open(io.BytesIO(data)).getexif()  # the original carries it
    r = world["p1"].post(f"/api/campaigns/{world['cid']}/media/portraits",
                         files={"file": ("me.jpg", data, "image/jpeg")})
    assert r.status_code == 201, r.text
    stored = world["p1"].get(f"/api/media/{r.json()['id']}").content
    assert not Image.open(io.BytesIO(stored)).getexif()


def test_upload_rate_limit(world, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "uploads_per_hour", 2)
    url = f"/api/campaigns/{world['cid']}/media/portraits"
    codes = [world["p1"].post(url, files={"file": ("a.jpg", jpeg_with_gps(), "image/jpeg")}).status_code
             for _ in range(3)]
    assert codes == [201, 201, 429]


def test_orphaned_uploads_are_cleaned_up(world, engine):
    from app.core.db import get_db
    from app.modules.media.router import remove_orphans

    r = world["p1"].post(f"/api/campaigns/{world['cid']}/media/portraits",
                         files={"file": ("a.jpg", jpeg_with_gps(), "image/jpeg")})
    mid = r.json()["id"]
    db = next(get_db())
    try:
        assert remove_orphans(db) == 0  # too new: the form using it may not be saved yet
        with engine.begin() as conn:
            conn.execute(text("UPDATE media_files SET created_at = created_at - interval '2 days'"))
        assert remove_orphans(db, older_than=timedelta(days=1)) == 1
    finally:
        db.close()
    assert world["p1"].get(f"/api/media/{mid}").status_code == 404


# ---- sessions and sign-in -----------------------------------------------------


def test_sign_out_everywhere_kills_copied_cookies(make_user):
    from fastapi.testclient import TestClient

    from app.main import app

    u = make_user("someone")
    copy = TestClient(app)
    copy.cookies.update(u.c.cookies)
    assert copy.get("/api/auth/me").status_code == 200
    assert u.post("/api/auth/logout?everywhere=true").status_code == 204
    assert copy.get("/api/auth/me").status_code == 401


def test_discord_cancel_goes_back_to_login_page(engine):
    from fastapi.testclient import TestClient

    from app.main import app

    r = TestClient(app).get("/api/auth/discord/callback?error=access_denied", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"].endswith("/login?error=cancelled")
    r = TestClient(app).get("/api/auth/discord/callback?code=x&state=y", follow_redirects=False)
    assert r.headers["location"].endswith("/login?error=expired")


def test_health_reports_schema_and_background(engine):
    from fastapi.testclient import TestClient

    from app.main import app

    body = TestClient(app).get("/api/health").json()
    assert body["checks"]["database"] == "ok" and body["checks"]["schema"]
    assert "publish_due" in body["checks"]["background"]


# ---- what players can see -----------------------------------------------------


def test_prep_maps_are_hidden_from_players(world):
    dm, p1 = world["dm"], world["p1"]
    prep = dm.post(f"/api/campaigns/{world['cid']}/maps", json={"name": "Lich's Tower",
                                                                 "visible_to_players": False}).json()
    assert [m["name"] for m in p1.get(f"/api/campaigns/{world['cid']}/maps").json()] == ["World map"]
    assert p1.get(f"/api/maps/{prep['id']}").status_code == 404
    assert dm.get(f"/api/maps/{prep['id']}").status_code == 200
    dm.patch(f"/api/maps/{prep['id']}", json={"visible_to_players": True})
    assert p1.get(f"/api/maps/{prep['id']}").status_code == 200


def test_dm_only_tiles_appear_once_revealed(world):
    dm, p1 = world["dm"], world["p1"]
    t = dm.post(f"/api/campaigns/{world['cid']}/tiles", json={"key": "lich", "name": "Lich's tower",
                                                                "category": "special", "dm_only": True}).json()
    names = lambda u: {x["name"] for x in u.get(f"/api/campaigns/{world['cid']}/tiles").json()}
    assert "Lich's tower" in names(dm) and "Lich's tower" not in names(p1)
    dm.put(f"/api/maps/{world['map']}/cells/0/0", json={"tile_id": t["id"], "visibility": "unknown"})
    assert "Lich's tower" not in names(p1)
    dm.post(f"/api/maps/{world['map']}/reveal", json={"cells": [{"q": 0, "r": 0}]})
    assert "Lich's tower" in names(p1)
