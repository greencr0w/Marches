import io

from PIL import Image


def C(world):
    return f"/api/campaigns/{world['cid']}/characters"


def settings(world, **kw):
    r = world["admin"].patch(f"/api/campaigns/{world['cid']}", json=kw)
    assert r.status_code == 200, r.text


def names(u, world, **params):
    return {c["name"] for c in u.get(C(world), params=params).json()}


def test_approval_flow_and_visibility(world):
    p1, p2, dm = world["p1"], world["p2"], world["dm"]
    settings(world, default_starting_xp=300, default_starting_gold=50)
    c = p1.post(C(world), json={"name": "Wren", "char_class": "Ranger 1", "sheet_url": "https://www.dndbeyond.com/characters/1"}).json()
    assert c["status"] == "pending" and c["starting_xp"] == 300
    assert names(p2, world) == set()  # pending characters aren't public
    assert names(p1, world) == {"Wren"}
    pending = dm.get(C(world), params={"status": "pending"}).json()
    assert pending[0]["can_review"]

    r = dm.post(f"/api/characters/{c['id']}/review", json={"decision": "approve", "starting_xp": 900, "starting_gold": 75})
    out = r.json()
    assert out["status"] == "active" and out["xp"] == 900 and out["level"] == 3 and out["starting_gold"] == 75
    assert names(p2, world) == {"Wren"}

    # Locked after approval, even for DMs
    assert dm.patch(f"/api/characters/{c['id']}", json={"starting_xp": 0}).status_code == 409
    # And it can't be deleted any more
    assert p1.delete(f"/api/characters/{c['id']}").status_code == 409


def test_rejection_and_resubmit(world):
    p1, dm = world["p1"], world["dm"]
    c = p1.post(C(world), json={"name": "Grimble"}).json()
    r = dm.post(f"/api/characters/{c['id']}/review", json={"decision": "reject", "note": "Point-buy please"}).json()
    assert r["status"] == "rejected" and r["review_note"] == "Point-buy please"
    r = p1.patch(f"/api/characters/{c['id']}", json={"biography": "fixed"}).json()
    assert r["status"] == "pending"


def test_players_cannot_review_or_set_starting_values(world):
    p1 = world["p1"]
    c = p1.post(C(world), json={"name": "Wren"}).json()
    assert p1.post(f"/api/characters/{c['id']}/review", json={"decision": "approve"}).status_code == 403
    assert p1.patch(f"/api/characters/{c['id']}", json={"starting_gold": 10000}).status_code == 403
    assert world["p2"].patch(f"/api/characters/{c['id']}", json={"name": "Hijack"}).status_code == 404


def test_auto_approve(world):
    settings(world, char_auto_approve=True)
    assert world["p1"].post(C(world), json={"name": "Quick"}).json()["status"] == "active"


def test_per_player_limit(world):
    settings(world, char_limit_per_player=1, char_auto_approve=True)
    p1, dm = world["p1"], world["dm"]
    first = p1.post(C(world), json={"name": "One"}).json()
    assert p1.post(C(world), json={"name": "Two"}).status_code == 409
    # Retiring frees the slot
    assert p1.post(f"/api/characters/{first['id']}/status", json={"status": "retired"}).json()["status"] == "retired"
    assert p1.post(C(world), json={"name": "Two"}).status_code == 201
    # Placeholders don't count, and only DMs make them
    assert p1.post(C(world), json={"name": "Stand-in", "is_placeholder": True}).status_code == 403
    r = dm.post(C(world), json={"name": "Stand-in", "is_placeholder": True, "owner_id": p1.user["id"]})
    assert r.status_code == 201 and r.json()["status"] == "active" and r.json()["owner_id"] == p1.user["id"]


def test_status_changes(world):
    settings(world, char_auto_approve=True)
    p1, dm = world["p1"], world["dm"]
    c = p1.post(C(world), json={"name": "Doomed"}).json()
    assert p1.post(f"/api/characters/{c['id']}/status", json={"status": "deceased"}).status_code == 403
    assert dm.post(f"/api/characters/{c['id']}/status", json={"status": "deceased"}).json()["status"] == "deceased"
    assert names(world["p2"], world) == {"Doomed"}  # history stays visible
    actions = [a["action"] for a in world["admin"].get(f"/api/campaigns/{world['cid']}/audit").json()]
    assert "character.status" in actions


def test_custom_attributes(world):
    admin, p1 = world["admin"], world["p1"]
    A = f"/api/campaigns/{world['cid']}/character-attributes"
    assert p1.post(A, json={"key": "faction", "label": "Faction"}).status_code == 403
    assert admin.post(A, json={"key": "faction", "label": "Faction", "kind": "select", "options": ["Guild", "Crown"],
                               "required": True}).status_code == 201
    admin.post(A, json={"key": "renown", "label": "Renown", "kind": "number", "player_editable": False})

    assert p1.post(C(world), json={"name": "X"}).status_code == 422  # faction required
    assert p1.post(C(world), json={"name": "X", "attributes": {"faction": "Pirates"}}).status_code == 422
    c = p1.post(C(world), json={"name": "X", "attributes": {"faction": "Guild", "renown": 99}}).json()
    assert c["attributes"] == {"faction": "Guild"}  # renown is DM-only, ignored at creation
    assert p1.patch(f"/api/characters/{c['id']}", json={"attributes": {"renown": 5}}).status_code == 403
    r = world["dm"].patch(f"/api/characters/{c['id']}", json={"attributes": {"renown": 5}})
    assert r.json()["attributes"] == {"faction": "Guild", "renown": 5}


def test_sheet_url_must_be_https(world):
    assert world["p1"].post(C(world), json={"name": "X", "sheet_url": "javascript:alert(1)"}).status_code == 422


def test_portrait(world):
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), "red").save(buf, "PNG")
    p1 = world["p1"]
    mid = p1.post(f"/api/campaigns/{world['cid']}/media/portraits", files={"file": ("p.png", buf.getvalue(), "image/png")}).json()["id"]
    assert p1.post(C(world), json={"name": "Face", "portrait_id": mid}).status_code == 201
    assert p1.post(C(world), json={"name": "Bad", "portrait_id": world["map"]}).status_code == 422


def test_ruleset_ladder_exposed(engine):
    from fastapi.testclient import TestClient

    from app.main import app

    rs = TestClient(app).get("/api/rulesets").json()
    assert rs[0]["xp_ladder"][:3] == [0, 300, 900]


def test_bad_timezone(world):
    r = world["admin"].patch(f"/api/campaigns/{world['cid']}", json={"timezone": "Mars/Olympus"})
    assert r.status_code == 422
    settings(world, timezone="Europe/London")


def test_dm_created_characters_are_approved(world):
    r = world["dm"].post(C(world), json={"name": "Made by DM", "owner_id": world["p1"].user["id"]})
    assert r.json()["status"] == "active" and r.json()["owner_id"] == world["p1"].user["id"]
