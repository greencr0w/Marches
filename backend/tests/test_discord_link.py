"""Linking a Discord account to an existing Marches account (for example the password admin), so the
bot's slash commands and buttons know who is pressing them."""

from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import text

from app.core.config import get_settings
from app.modules.users import router as users_router

DID = "123456789012345678"


@pytest.fixture
def discord(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "discord_client_id", "cid")
    monkeypatch.setattr(s, "discord_client_secret", "secret")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth2/token"):
            return httpx.Response(200, json={"access_token": "tok"})
        return httpx.Response(200, json={"id": DID, "username": "greenie", "global_name": "Green", "avatar": None})

    real = httpx.Client
    monkeypatch.setattr(users_router.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))


def _round_trip(client, start: str) -> str:
    r = client.get(start, follow_redirects=False)
    assert r.status_code == 302, r.text
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    r = client.get(f"/api/auth/discord/callback?code=c&state={state}", follow_redirects=False)
    assert r.status_code == 302
    return r.headers["location"]


def _discord_id(engine, uid):
    with engine.connect() as conn:
        return conn.execute(text("SELECT discord_id FROM users WHERE id = :u"), {"u": uid}).scalar()


def test_link_discord_to_signed_in_account(world, discord, engine):
    admin = world["admin"]
    cid = world["cid"]
    s = admin.get(f"/api/campaigns/{cid}/my-settings").json()
    assert s["has_discord"] is False and s["discord_enabled"] is True
    loc = _round_trip(admin, f"/api/auth/discord/link?next=/c/{cid}")
    assert loc == f"http://testserver/c/{cid}?discord=linked"
    assert _discord_id(engine, admin.user["id"]) == DID
    assert admin.get(f"/api/campaigns/{cid}/my-settings").json()["has_discord"] is True
    # The bot can now act as them.
    bot = {"Authorization": "Bot " + get_settings().bot_api_token, "X-Discord-User": DID}
    from fastapi.testclient import TestClient

    from app.main import app

    assert TestClient(app).get(f"/api/campaigns/{cid}/characters", headers=bot).status_code == 200


def test_link_takes_over_an_empty_discord_account(world, discord, engine, make_user):
    from fastapi.testclient import TestClient

    from app.main import app

    # An earlier "Sign in with Discord" made a second, empty account.
    stray = TestClient(app)
    assert "/login" not in _round_trip(stray, "/api/auth/discord/login")
    assert _discord_id(engine, world["admin"].user["id"]) is None
    loc = _round_trip(world["admin"], "/api/auth/discord/link")
    assert loc.endswith("?discord=linked")
    assert _discord_id(engine, world["admin"].user["id"]) == DID
    # Signing in with Discord now lands on the linked account.
    again = TestClient(app)
    _round_trip(again, "/api/auth/discord/login")
    assert again.get("/api/auth/me").json()["id"] == world["admin"].user["id"]


def test_link_refuses_an_account_in_use(world, discord, engine):
    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET discord_id = :d WHERE id = :u"), {"d": DID, "u": world["p1"].user["id"]})
    loc = _round_trip(world["admin"], "/api/auth/discord/link")
    assert loc.endswith("?discord=taken")
    assert _discord_id(engine, world["admin"].user["id"]) is None
    assert _discord_id(engine, world["p1"].user["id"]) == DID


def test_link_needs_sign_in_and_stays_on_site(world, discord):
    from fastapi.testclient import TestClient

    from app.main import app

    assert TestClient(app).get("/api/auth/discord/link", follow_redirects=False).status_code == 401
    loc = _round_trip(world["admin"], "/api/auth/discord/link?next=//evil.example/x")
    assert loc == "http://testserver/?discord=linked"
