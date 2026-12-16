import io
import sys

import pytest
from fastapi.testclient import TestClient

from app import cli
from app.main import app

PW = "correct horse battery"


def create_admin(monkeypatch, name="admin", pw=PW):
    monkeypatch.setattr(sys, "stdin", io.StringIO(pw + "\n"))
    cli.main(["create-admin", name, "--password-stdin"])


def browser() -> TestClient:
    c = TestClient(app)
    c.get("/api/auth/config")
    c.headers["X-CSRF-Token"] = c.cookies["marches_csrf"]
    return c


def login(c, username="admin", password=PW):
    return c.post("/api/auth/login", json={"username": username, "password": password})


def test_local_admin_signs_in_without_discord(engine, monkeypatch):
    c = browser()
    assert c.get("/api/auth/config").json()["password_login"] is False
    create_admin(monkeypatch)
    assert c.get("/api/auth/config").json()["password_login"] is True
    r = login(c)
    assert r.status_code == 200
    assert r.json()["is_superuser"] and r.json()["has_password"]
    assert c.post("/api/campaigns", json={"name": "Run by the admin"}).status_code == 201


def test_local_admin_manages_discord_style_accounts(engine, monkeypatch, make_user):
    create_admin(monkeypatch)
    admin = browser()
    login(admin)
    camp = admin.post("/api/campaigns", json={"name": "C"}).json()
    # Local admin exists first, so a later sign-up is NOT promoted to site admin.
    player = make_user("discord-ish")
    assert player.user["is_superuser"] is False
    player.post("/api/campaigns/join", json={"code": camp["join_code"]})
    url = f"/api/campaigns/{camp['id']}/members/{player.user['id']}"
    assert admin.patch(url, json={"role": "dm"}).json()["role"] == "dm"
    assert admin.patch(url, json={"role": "player"}).json()["role"] == "player"


def test_wrong_password_and_lockout(engine, monkeypatch):
    from app.modules.users import router as auth

    monkeypatch.setattr(auth, "MAX_FAILURES", 5)
    create_admin(monkeypatch)
    c = browser()
    assert login(c, "nobody").status_code == 401
    for _ in range(5):
        assert login(c, password="wrong").status_code == 401
    assert login(c).status_code == 429  # locked even with the right password


class FakeRedis:
    def __init__(self):
        self.d = {}

    def get(self, k):
        return self.d.get(k)

    def incr(self, k):
        self.d[k] = self.d.get(k, 0) + 1

    def expire(self, *a, **kw):
        pass


def test_throttle_is_per_address_so_strangers_cannot_lock_the_admin_out(engine, monkeypatch):
    from app.modules.users import router as auth

    fake = FakeRedis()
    monkeypatch.setattr(auth, "_redis", lambda: fake)
    create_admin(monkeypatch)
    c = browser()
    for _ in range(5):
        assert login(c, password="wrong").status_code == 401
    assert login(c).status_code == 429  # this address is throttled for this account
    # Someone else, from another address, can still sign in: the account itself isn't locked.
    monkeypatch.setattr(auth, "_client_ip", lambda request: "203.0.113.9")
    assert login(browser()).status_code == 200


def test_dev_login_cannot_take_over_local_account(engine, monkeypatch, make_user):
    create_admin(monkeypatch)
    impostor = make_user("admin")
    assert impostor.user["is_superuser"] is False


def test_set_password_signs_out_old_sessions(engine, monkeypatch):
    create_admin(monkeypatch)
    c = browser()
    login(c)
    monkeypatch.setattr(sys, "stdin", io.StringIO("another long password\n"))
    cli.main(["set-password", "admin", "--password-stdin"])
    assert c.get("/api/auth/me").status_code == 401
    assert login(c, password="another long password").status_code == 200


def test_change_own_password(engine, monkeypatch):
    create_admin(monkeypatch)
    c = browser()
    login(c)
    assert c.post("/api/auth/password", json={"current_password": "nope", "new_password": "x" * 12}).status_code == 403
    assert c.post("/api/auth/password", json={"current_password": PW, "new_password": "short"}).status_code == 422
    r = c.post("/api/auth/password", json={"current_password": PW, "new_password": "a brand new password"})
    assert r.status_code == 204
    assert c.get("/api/auth/me").status_code == 200  # this session stays signed in


def test_weak_password_rejected(engine, monkeypatch):
    with pytest.raises(SystemExit):
        create_admin(monkeypatch, pw="short")


def test_cli_runs_standalone(engine):
    """The CLI runs in a fresh process (no app.main import), as it will in the container."""
    import os
    import subprocess

    backend = os.path.dirname(os.path.dirname(__file__))
    r = subprocess.run(
        [sys.executable, "-m", "app.cli", "create-admin", "standalone", "--password-stdin"],
        input=PW + "\n", capture_output=True, text=True, cwd=backend, env=os.environ.copy(), timeout=60, check=False,
    )
    assert r.returncode == 0, r.stderr


def test_create_admin_if_missing_is_idempotent(engine, monkeypatch):
    """The one-shot compose service runs this on every deploy: it must not fail or reset the password."""
    create_admin(monkeypatch)
    with pytest.raises(SystemExit):
        create_admin(monkeypatch, pw="a different password")
    monkeypatch.setattr(sys, "stdin", io.StringIO("a different password\n"))
    cli.main(["create-admin", "admin", "--password-stdin", "--if-missing"])
    assert login(browser()).status_code == 200


def test_quickstart_doc_matches_bot_invite_permissions():
    """docs/compose-quickstart.md spells out the bot invite link; keep its permissions number current."""
    from pathlib import Path

    from app.modules.discord.router import BOT_PERMISSIONS

    doc = Path(__file__).resolve().parents[2] / "docs" / "compose-quickstart.md"
    if not doc.exists():  # backend-only checkout (e.g. the image)
        pytest.skip("docs not present")
    assert f"scope=bot+applications.commands&permissions={BOT_PERMISSIONS}" in doc.read_text()
