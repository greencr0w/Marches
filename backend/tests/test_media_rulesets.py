import io

from PIL import Image

from app.rulesets.dnd5e_2014 import DnD5e2014


def png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), "green").save(buf, "PNG")
    return buf.getvalue()


def test_tile_image_upload_and_access(world, make_user):
    dm, p1 = world["dm"], world["p1"]
    r = dm.post(f"/api/campaigns/{world['cid']}/media/tiles", files={"file": ("t.png", png(), "image/png")})
    assert r.status_code == 201, r.text
    mid = r.json()["id"]
    assert p1.get(f"/api/media/{mid}").status_code == 404  # not on any tile yet: DM's eyes only
    dm.post(f"/api/campaigns/{world['cid']}/tiles", json={"key": "fen", "name": "Fen", "category": "wetland",
                                                            "image_id": mid})
    got = p1.get(f"/api/media/{mid}")
    assert got.status_code == 200 and got.headers["content-type"] == "image/png"
    assert make_user("outsider").get(f"/api/media/{mid}").status_code == 404


def test_upload_rejects_non_images(world):
    r = world["dm"].post(f"/api/campaigns/{world['cid']}/media/tiles",
                         files={"file": ("x.svg", b"<svg onload=alert(1)>", "image/svg+xml")})
    assert r.status_code == 415


def test_player_cannot_upload(world):
    r = world["p1"].post(f"/api/campaigns/{world['cid']}/media/tiles", files={"file": ("t.png", png(), "image/png")})
    assert r.status_code == 403


def test_dnd5e_levels():
    rs = DnD5e2014()
    assert [rs.level_for_xp(x) for x in (0, 299, 300, 355000, 10**7)] == [1, 1, 2, 20, 20]
