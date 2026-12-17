"""Deleting a whole campaign: admins only, name confirmation, everything inside goes with it."""

from pathlib import Path

from sqlalchemy import text

from app.core.config import get_settings
from tests.test_adventures import create, signup
from tests.test_economy import grant, item
from tests.test_media_rulesets import png


def _fill(w):
    """Touch as many campaign-scoped tables as practical, including ones with RESTRICT links between them."""
    cid = w["cid"]
    sword = item(w, "Longsword")
    assert grant(w, w["p1c"], [(sword, 1)], coins={"gp": 100}).status_code in (200, 201)
    a = create(w)
    signup(w, "p2", a["id"])
    assert w["dm"].post(f"/api/campaigns/{cid}/wiki", json={"title": "The Old Road", "body": "x"}).status_code == 201
    assert w["dm"].post(f"/api/campaigns/{cid}/journal", json={"title": "Recap", "body": "y"}).status_code == 201
    assert w["dm"].post(f"/api/campaigns/{cid}/hubs", json={"name": "Fallowmere"}).status_code == 201
    r = w["dm"].post(f"/api/campaigns/{cid}/media/tiles", files={"file": ("t.png", png(), "image/png")})
    assert r.status_code == 201, r.text
    return r.json()


def test_admin_deletes_campaign_and_everything_in_it(party, engine):
    cid, admin = party["cid"], party["admin"]
    media = _fill(party)
    other = admin.post("/api/campaigns", json={"name": "Another"}).json()
    root = Path(get_settings().storage_path).resolve()
    with engine.connect() as conn:
        rel = conn.execute(text("SELECT path FROM media_files WHERE id = :i"), {"i": media["id"]}).scalar_one()
    assert (root / rel).is_file()

    # Players and DMs can't; the name must match exactly.
    assert party["dm"].delete(f"/api/campaigns/{cid}", params={"confirm": "The Marches"}).status_code == 403
    assert party["p1"].delete(f"/api/campaigns/{cid}", params={"confirm": "The Marches"}).status_code == 403
    assert admin.delete(f"/api/campaigns/{cid}").status_code == 400
    assert admin.delete(f"/api/campaigns/{cid}", params={"confirm": "the marches"}).status_code == 400

    r = admin.delete(f"/api/campaigns/{cid}", params={"confirm": "The Marches"})
    assert r.status_code == 204, r.text
    assert admin.get(f"/api/campaigns/{cid}").status_code == 404
    assert party["p1"].get("/api/campaigns").json() == []
    assert [c["id"] for c in admin.get("/api/campaigns").json()] == [other["id"]]
    assert not (root / rel).exists() and not (root / rel).parent.exists()

    with engine.connect() as conn:
        tables = conn.execute(text(
            "SELECT table_name FROM information_schema.columns WHERE table_schema = 'public' AND column_name = 'campaign_id'"
        )).scalars().all()
        assert len(tables) > 20
        for t in tables:
            n = conn.execute(text(f'SELECT count(*) FROM "{t}" WHERE campaign_id = :c'), {"c": cid}).scalar_one()
            assert n == 0, t
        # Accounts survive: only the campaign went.
        assert conn.execute(text("SELECT count(*) FROM users")).scalar_one() == 6


def test_unknown_campaign_is_404(world):
    assert world["admin"].delete("/api/campaigns/00000000-0000-0000-0000-000000000000",
                                 params={"confirm": "x"}).status_code == 404


def test_api_keys_cannot_delete(world):
    from tests.test_api_keys import K, tool

    for scopes in (["read"], ["read", "rewards"]):
        r = world["admin"].post(K(world), json={"name": "Bot", "scopes": scopes})
        assert r.status_code == 201, r.text
        t = tool(r.json()["token"])
        assert t.delete(f"/api/campaigns/{world['cid']}", params={"confirm": "The Marches"}).status_code == 403
    assert world["admin"].get(f"/api/campaigns/{world['cid']}").status_code == 200
