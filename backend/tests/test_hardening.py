"""Second hardening pass: races that used to 500, error shapes, request ids, query counts."""

import contextlib
import logging

from fastapi import APIRouter
from sqlalchemy import event

from tests.test_review_fixes import run_together


@contextlib.contextmanager
def count_queries(engine):
    n = [0]

    def cb(*a, **k):
        n[0] += 1

    event.listen(engine, "before_cursor_execute", cb)
    try:
        yield n
    finally:
        event.remove(engine, "before_cursor_execute", cb)


# ---- races that used to end in a 500 or break a rule ---------------------------------


def test_joining_twice_at_once_is_fine(world, make_user):
    u = make_user("newbie")
    code = world["admin"].get(f"/api/campaigns/{world['cid']}").json()["join_code"]
    assert run_together(*[lambda: u.post("/api/campaigns/join", json={"code": code}).status_code] * 4) == [200] * 4
    members = world["admin"].get(f"/api/campaigns/{world['cid']}/members").json()
    assert sum(m["user_id"] == u.user["id"] for m in members) == 1


def test_first_availability_saves_at_once(world):
    p = world["p1"]
    url = f"/api/campaigns/{world['cid']}/availability"
    results = run_together(*[lambda i=i: p.put(url, json={"slots": [i]}).status_code for i in range(4)])
    assert results == [200] * 4
    assert len(p.get(url).json()["mine"]) == 1


def test_character_limit_holds_under_quick_creates(world):
    world["admin"].patch(f"/api/campaigns/{world['cid']}", json={"char_auto_approve": True, "char_limit_per_player": 1})
    p = world["p1"]
    url = f"/api/campaigns/{world['cid']}/characters"
    results = run_together(*[lambda i=i: p.post(url, json={"name": f"c{i}"}).status_code for i in range(4)])
    assert sorted(results) == [201, 409, 409, 409]
    assert len([c for c in p.get(url).json() if c["owner_id"] == p.user["id"]]) == 1


def test_duplicate_currency_key_is_a_409(world):
    a = world["admin"]
    url = f"/api/campaigns/{world['cid']}/currencies"
    results = run_together(*[lambda: a.post(url, json={"key": "gem", "name": "Gems"}).status_code] * 3)
    assert sorted(results) == [201, 409, 409]


# ---- error shape and request ids ------------------------------------------------------


def test_every_response_has_a_request_id(world):
    r = world["p1"].get("/api/auth/me")
    assert len(r.headers["x-request-id"]) >= 8
    r = world["p1"].get("/api/auth/me", headers={"X-Request-ID": "trace-12345678"})
    assert r.headers["x-request-id"] == "trace-12345678"
    r = world["p1"].get("/api/auth/me", headers={"X-Request-ID": "bad id\nwith newline"})
    assert r.headers["x-request-id"] != "bad id\nwith newline"


def _boom_routes():
    from app.main import app

    router = APIRouter()

    @router.get("/api/_test/boom")
    def boom():
        raise RuntimeError("kaboom")

    @router.get("/api/_test/conflict")
    def conflict():
        from sqlalchemy.exc import IntegrityError

        raise IntegrityError("insert", {}, Exception("duplicate key"))

    app.include_router(router)
    return app


def test_unexpected_errors_are_json_with_the_request_id(world, caplog):
    _boom_routes()
    caplog.set_level(logging.ERROR)
    r = world["p1"].get("/api/_test/boom")
    assert r.status_code == 500
    body = r.json()
    assert body["request_id"] == r.headers["x-request-id"]
    assert "kaboom" not in body["detail"]  # no internals leak to the browser
    assert any("kaboom" in (rec.exc_text or "") or rec.exc_info for rec in caplog.records)

    r = world["p1"].get("/api/_test/conflict")
    assert r.status_code == 409 and r.json()["request_id"]


def test_health_reports_a_dead_database_as_503(world, monkeypatch):
    from app import main

    class Dead:
        def connect(self):
            raise OSError("connection refused")

    monkeypatch.setattr(main, "get_engine", lambda: Dead())
    r = world["p1"].get("/api/health")
    assert r.status_code == 503 and r.json()["checks"]["database"] == "down"


# ---- query counts don't grow with the campaign ---------------------------------------


def test_member_list_is_not_one_query_per_member(world, make_user, engine):
    url = f"/api/campaigns/{world['cid']}/members"
    with count_queries(engine) as before:
        world["dm"].get(url)
    code = world["admin"].get(f"/api/campaigns/{world['cid']}").json()["join_code"]
    for i in range(10):
        make_user(f"extra{i}").post("/api/campaigns/join", json={"code": code})
    with count_queries(engine) as after:
        assert len(world["dm"].get(url).json()) == 14
    assert after[0] == before[0]
