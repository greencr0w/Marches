from fastapi.testclient import TestClient

from app.main import app


def test_health(engine):
    assert TestClient(app).get("/api/health").json()["status"] == "ok"


def test_first_user_is_superuser(make_user):
    assert make_user("first").user["is_superuser"] is True
    assert make_user("second").user["is_superuser"] is False


def test_unsafe_request_without_csrf_is_rejected(make_user):
    u = make_user("admin")
    del u.c.headers["X-CSRF-Token"]
    assert u.post("/api/campaigns", json={"name": "x"}).status_code == 403


def test_unauthenticated(engine):
    c = TestClient(app)
    assert c.get("/api/auth/me").status_code == 401
    assert c.get("/api/campaigns").status_code == 401


def test_only_site_admin_creates_campaigns(make_user):
    make_user("admin")
    assert make_user("bob").post("/api/campaigns", json={"name": "x"}).status_code == 403


def test_roles_and_dashboards(world):
    cid = world["cid"]
    roles = {u: world[u].get(f"/api/campaigns/{cid}").json()["my_role"] for u in ("admin", "dm", "p1")}
    assert roles == {"admin": "admin", "dm": "dm", "p1": "player"}
    # join code is only shown to admins
    assert world["admin"].get(f"/api/campaigns/{cid}").json()["join_code"]
    assert world["p1"].get(f"/api/campaigns/{cid}").json()["join_code"] is None


def test_non_member_gets_404(world, make_user):
    outsider = make_user("outsider")
    assert outsider.get(f"/api/campaigns/{world['cid']}").status_code == 404
    assert outsider.get(f"/api/maps/{world['map']}").status_code == 404


def test_cannot_remove_last_admin(world):
    admin = world["admin"]
    r = admin.patch(f"/api/campaigns/{world['cid']}/members/{admin.user['id']}", json={"role": "player"})
    assert r.status_code == 409


def test_player_cannot_change_roles_or_read_audit(world):
    p1 = world["p1"]
    r = p1.patch(f"/api/campaigns/{world['cid']}/members/{p1.user['id']}", json={"role": "admin"})
    assert r.status_code == 403
    assert p1.get(f"/api/campaigns/{world['cid']}/audit").status_code == 403


def test_audit_records_changes(world):
    actions = [a["action"] for a in world["admin"].get(f"/api/campaigns/{world['cid']}/audit").json()]
    assert "campaign.create" in actions and "member.role" in actions and actions.count("member.join") == 3


def test_rotate_join_code(world):
    admin = world["admin"]
    old = admin.get(f"/api/campaigns/{world['cid']}").json()["join_code"]
    new = admin.post(f"/api/campaigns/{world['cid']}/join-code").json()["join_code"]
    assert new != old
