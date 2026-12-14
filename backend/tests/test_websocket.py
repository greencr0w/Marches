"""Live updates: who may connect, what they hear, and being cut off when removed."""

import json
import os

import pytest
from starlette.websockets import WebSocketDisconnect

from tests.test_adventures import create, signup

REDIS = os.environ.get("REDIS_TEST_URL", "")


def connect(api, cid, origin="http://testserver"):
    return api.c.websocket_connect(f"/ws/campaigns/{cid}", headers={"origin": origin})


def refused(api, cid, **kw) -> int:
    with pytest.raises(WebSocketDisconnect) as e, connect(api, cid, **kw) as ws:
        ws.receive_text()
    return e.value.code


def test_who_may_connect(world, make_user):
    from fastapi.testclient import TestClient

    from app.main import app

    anon = type("Anon", (), {"c": TestClient(app)})()
    assert refused(anon, world["cid"]) == 4401
    assert refused(make_user("outsider"), world["cid"]) == 4404
    assert refused(world["p1"], world["cid"], origin="https://evil.example") == 4403


@pytest.fixture
def live(monkeypatch):
    if not REDIS:
        pytest.skip("set REDIS_TEST_URL to run live-update tests")
    from app.core import events
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "redis_url", REDIS)
    events._client.cache_clear()
    yield
    events._client.cache_clear()


def next_event(ws, wanted: str) -> dict:
    for _ in range(20):
        e = json.loads(ws.receive_text())
        if e["type"] == wanted:
            return e
    raise AssertionError(f"no {wanted} event")


def test_events_reach_members_and_notifications_stay_private(live, party):
    with connect(party["p1"], party["cid"]) as p1, connect(party["p2"], party["cid"]) as p2:
        party["dm"].put(f"/api/maps/{party['map']}/cells/0/0", json={"visibility": "unknown"})
        assert next_event(p1, "map.updated")["map_id"] == party["map"]
        a = create(party)
        signup(party, "p1", a["id"])  # p1 gets a "confirmed" notification
        assert next_event(p1, "notifications.updated")
        # p2 hears about the adventures but never about p1's notification. Notification events are
        # published before the adventure event, so a leak would have arrived by now.
        seen = []
        while len([t for t in seen if t == "adventures.updated"]) < 2:  # create, then signup
            seen.append(json.loads(p2.receive_text())["type"])
        assert "notifications.updated" not in seen


def test_removed_member_is_disconnected(live, party):
    with connect(party["p1"], party["cid"]) as ws:
        party["admin"].delete(f"/api/campaigns/{party['cid']}/members/{party['p1'].user['id']}")
        with pytest.raises(WebSocketDisconnect) as e:
            for _ in range(20):
                ws.receive_text()
        assert e.value.code == 4404
