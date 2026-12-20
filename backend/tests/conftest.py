import os

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://marches:marches@localhost:5432/marches_test")
os.environ["DEV_LOGIN"] = "true"
os.environ["REDIS_URL"] = ""
os.environ["PUBLIC_URL"] = "http://testserver"
os.environ["BOT_API_TOKEN"] = "test-bot-token-" + "x" * 32

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import get_settings
from app.core.db import set_engine

BACKEND = os.path.dirname(os.path.dirname(__file__))


@pytest.fixture(scope="session")
def engine(tmp_path_factory):
    get_settings.cache_clear()
    os.environ["STORAGE_PATH"] = str(tmp_path_factory.mktemp("storage"))
    url = os.environ["DATABASE_URL"]
    eng = create_engine(url)
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    cfg = Config(os.path.join(BACKEND, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND, "migrations"))
    command.upgrade(cfg, "head")
    set_engine(eng)
    return eng


@pytest.fixture(autouse=True)
def clean(engine):
    yield
    with engine.begin() as conn:
        # DELETE, not TRUNCATE ... CASCADE, which would also wipe the built-in tiles.
        for table in ("session_outcomes", "catchup_marks", "wiki_links", "wiki_revisions", "wiki_pages", "hub_dms", "leads", "hubs",
                      "journal_links", "journal_entries", "map_markers", "hex_cells", "maps",
                      "discord_outbox", "wiki_templates", "wiki_page_knowledge", "marker_knowledge", "handout_recipients", "handouts", "random_rolls", "random_tables", "downtime_requests", "downtime_activities", "tradesmen", "trade_lines", "trades", "inventory_entries", "loot_entries", "loot_tables",
                      "economy_txns", "shop_stock", "shops", "factions", "items", "ledger_entries", "currencies", "signups",
                      "proposal_interest", "adventure_proposals", "adventures", "adventure_series", "availability", "notifications",
                      "character_sheet_imports", "character_rolls", "characters", "character_attribute_defs", "audit_logs",
                      "api_keys", "safety_reports", "reputation_entries", "time_poll_votes", "time_polls", "calendar_feeds", "campaign_members"):
            conn.execute(text(f"DELETE FROM {table}"))
        conn.execute(text("DELETE FROM tile_definitions WHERE campaign_id IS NOT NULL"))
        for table in ("media_files", "campaigns", "users"):
            conn.execute(text(f"DELETE FROM {table}"))


class Api:
    """A signed-in browser: keeps cookies and sends the CSRF header."""

    def __init__(self, app, username: str):
        self.c = TestClient(app)
        self.c.get("/api/auth/config")
        self.c.headers["X-CSRF-Token"] = self.c.cookies["marches_csrf"]
        r = self.c.post("/api/auth/dev-login", json={"username": username})
        assert r.status_code == 200, r.text
        self.user = r.json()

    def __getattr__(self, name):
        return getattr(self.c, name)


@pytest.fixture
def make_user(engine):
    from app.main import app

    return lambda name: Api(app, name)


@pytest.fixture
def world(make_user):
    """Admin (first user, superuser) + a DM + two players in one campaign."""
    admin = make_user("admin")
    dm = make_user("dungeonmaster")
    p1 = make_user("player1")
    p2 = make_user("player2")
    camp = admin.post("/api/campaigns", json={"name": "The Marches"}).json()
    for u in (dm, p1, p2):
        assert u.post("/api/campaigns/join", json={"code": camp["join_code"]}).status_code == 200
    r = admin.patch(f"/api/campaigns/{camp['id']}/members/{dm.user['id']}", json={"role": "dm"})
    assert r.status_code == 200
    map_id = admin.get(f"/api/campaigns/{camp['id']}/maps").json()[0]["id"]
    tiles = {t["key"]: t["id"] for t in admin.get(f"/api/campaigns/{camp['id']}/tiles").json()}
    return {"admin": admin, "dm": dm, "p1": p1, "p2": p2, "cid": camp["id"], "map": map_id, "tiles": tiles}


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
