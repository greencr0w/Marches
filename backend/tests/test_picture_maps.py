"""Picture maps with pins, close-ups linked to hexes, marker links, and the party marker."""

import io

from PIL import Image


def png(w=640, h=480) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 180, 140)).save(buf, "PNG")
    return buf.getvalue()


def upload(u, world):
    return u.post(f"/api/campaigns/{world['cid']}/media/maps", files={"file": ("m.png", png(), "image/png")})


def picture_map(world, **kw):
    img = upload(world["dm"], world).json()
    body = {"name": "Thornwick", "kind": "image", "image_id": img["id"], **kw}
    r = world["dm"].post(f"/api/campaigns/{world['cid']}/maps", json=body)
    assert r.status_code == 201, r.text
    return r.json(), img


def cell(world, q, r, vis):
    r_ = world["dm"].put(f"/api/maps/{world['map']}/cells/{q}/{r}", json={"tile_id": world["tiles"]["forest"],
                                                                         "visibility": vis})
    assert r_.status_code == 200


def test_only_dms_upload_map_pictures(world):
    assert upload(world["p1"], world).status_code == 403
    assert upload(world["dm"], world).status_code == 201


def test_picture_map_with_pins(world):
    dm, p1 = world["dm"], world["p1"]
    m, img = picture_map(world)
    assert (m["kind"], m["image_width"], m["image_height"]) == ("image", 640, 480)

    pins = f"/api/maps/{m['id']}/markers"
    assert dm.post(pins, json={"label": "Gate", "visibility": "revealed"}).status_code == 422  # needs x, y
    assert dm.post(pins, json={"label": "Gate", "x": 1.5, "y": 0.2}).status_code == 422
    assert dm.post(pins, json={"label": "Gate", "x": 0.4, "y": 0.2, "visibility": "revealed"}).status_code == 201
    assert dm.post(pins, json={"label": "Thieves' den", "x": 0.7, "y": 0.6, "visibility": "dm_only"}).status_code == 201

    view = p1.get(f"/api/maps/{m['id']}").json()
    assert [(mk["label"], mk["x"], mk["y"]) for mk in view["markers"]] == [("Gate", 0.4, 0.2)]
    assert p1.get(f"/api/media/{img['id']}").status_code == 200

    # No hexes on a picture map, and no player sketches either.
    assert dm.put(f"/api/maps/{m['id']}/cells/0/0", json={}).status_code == 422
    assert dm.post(f"/api/maps/{m['id']}/reveal", json={"cells": [{"q": 0, "r": 0}]}).status_code == 422
    r = p1.post(f"/api/maps/{m['id']}/sketches", json={"kind": "site", "label": "x", "points": [[0, 0]]})
    assert r.status_code == 422
    # Hex markers can't take x and y.
    r = dm.post(f"/api/maps/{world['map']}/markers", json={"label": "x", "q": 1, "r": 1, "x": 0.5, "y": 0.5})
    assert r.status_code == 422


def test_hidden_picture_map_hides_its_picture(world):
    m, img = picture_map(world, visible_to_players=False)
    p1 = world["p1"]
    assert p1.get(f"/api/media/{img['id']}").status_code == 404
    assert m["id"] not in [x["id"] for x in p1.get(f"/api/campaigns/{world['cid']}/maps").json()]
    world["dm"].patch(f"/api/maps/{m['id']}", json={"visible_to_players": True})
    assert p1.get(f"/api/media/{img['id']}").status_code == 200


def test_picture_map_needs_a_map_picture(world):
    dm = world["dm"]
    tile = dm.post(f"/api/campaigns/{world['cid']}/media/tiles", files={"file": ("t.png", png(64, 64), "image/png")})
    r = dm.post(f"/api/campaigns/{world['cid']}/maps", json={"name": "x", "kind": "image", "image_id": tile.json()["id"]})
    assert r.status_code == 422
    r = dm.post(f"/api/campaigns/{world['cid']}/maps", json={"name": "x", "kind": "image"})
    assert r.status_code == 422


def test_close_up_hides_its_hex_until_revealed(world):
    """A city plan linked to a fogged hex must not tell players where that hex is."""
    dm, p1 = world["dm"], world["p1"]
    cell(world, 4, 4, "unknown")
    m, _ = picture_map(world, parent_map_id=world["map"], parent_q=4, parent_r=4)
    assert (m["parent_q"], m["parent_r"]) == (4, 4)

    mine = {x["id"]: x for x in p1.get(f"/api/campaigns/{world['cid']}/maps").json()}[m["id"]]
    assert mine["parent_map_id"] is None and mine["parent_q"] is None
    assert p1.get(f"/api/maps/{m['id']}").json()["map"]["parent_q"] is None

    dm.post(f"/api/maps/{world['map']}/reveal", json={"cells": [{"q": 4, "r": 4}]})
    mine = {x["id"]: x for x in p1.get(f"/api/campaigns/{world['cid']}/maps").json()}[m["id"]]
    assert (mine["parent_map_id"], mine["parent_q"], mine["parent_r"]) == (world["map"], 4, 4)

    # Half a link, a link off the map, or a link to itself are refused.
    assert dm.patch(f"/api/maps/{m['id']}", json={"parent_q": 2}).status_code == 200  # still has map and r
    assert dm.patch(f"/api/maps/{m['id']}", json={"parent_map_id": None}).status_code == 422
    assert dm.patch(f"/api/maps/{m['id']}", json={"parent_q": -80}).status_code == 422
    assert dm.patch(f"/api/maps/{m['id']}", json={"parent_map_id": m["id"]}).status_code == 422
    r = dm.patch(f"/api/maps/{m['id']}", json={"parent_map_id": None, "parent_q": None, "parent_r": None})
    assert r.status_code == 200 and r.json()["parent_map_id"] is None


def test_marker_links_respect_visibility(world):
    dm, p1 = world["dm"], world["p1"]
    cell(world, 2, 2, "revealed")
    secret, _ = picture_map(world, name="Lich vault", visible_to_players=False)
    public, _ = picture_map(world, name="Thornwick")
    canon = dm.post(f"/api/campaigns/{world['cid']}/journal", json={
        "kind": "official", "title": "The fall of Thornwick", "body": "...", "submit": True}).json()
    notes = dm.post(f"/api/campaigns/{world['cid']}/journal", json={
        "kind": "dm_private", "title": "Lich plans", "body": "..."}).json()

    base = {"q": 2, "r": 2, "visibility": "revealed"}
    mk = f"/api/maps/{world['map']}/markers"
    a = dm.post(mk, json={**base, "label": "Thornwick", "link_map_id": public["id"], "link_entry_id": canon["id"]})
    b = dm.post(mk, json={**base, "label": "Crypt", "link_map_id": secret["id"], "link_entry_id": notes["id"]})
    assert a.status_code == b.status_code == 201
    assert b.json()["link_map_name"] == "Lich vault"  # DMs see every link

    seen = {m["label"]: m for m in p1.get(f"/api/maps/{world['map']}").json()["markers"]}
    assert seen["Thornwick"]["link_map_name"] == "Thornwick"
    assert seen["Thornwick"]["link_entry_title"] == canon["title"]
    # The hidden map and the DM's private notes are dropped, names and all.
    assert seen["Crypt"]["link_map_id"] is None and seen["Crypt"]["link_map_name"] is None
    assert seen["Crypt"]["link_entry_id"] is None and seen["Crypt"]["link_entry_title"] is None
    # The DM's player preview matches.
    prev = {m["label"]: m for m in dm.get(f"/api/maps/{world['map']}?as_player=true").json()["markers"]}
    assert prev["Crypt"]["link_map_id"] is None and prev["Crypt"]["link_entry_id"] is None

    # Links must stay inside the campaign and can't point at the marker's own map.
    assert dm.post(mk, json={**base, "label": "x", "link_map_id": world["map"]}).status_code == 422
    other = world["admin"].post("/api/campaigns", json={"name": "Elsewhere"}).json()
    other_map = world["admin"].get(f"/api/campaigns/{other['id']}/maps").json()[0]["id"]
    assert world["admin"].post(mk, json={**base, "label": "x", "link_map_id": other_map}).status_code == 422


def test_party_marker_moves(world):
    dm, p1 = world["dm"], world["p1"]
    for q in (3, 4):
        cell(world, q, 3, "revealed")
    cell(world, 5, 3, "unknown")
    party = dm.post(f"/api/maps/{world['map']}/markers", json={
        "q": 3, "r": 3, "kind": "party", "label": "The Lanterns", "visibility": "revealed"}).json()
    assert dm.patch(f"/api/markers/{party['id']}", json={"q": 4}).status_code == 200
    assert [(m["q"], m["r"]) for m in p1.get(f"/api/maps/{world['map']}").json()["markers"]] == [(4, 3)]
    # Moving into fog hides it again rather than giving the hex away.
    dm.patch(f"/api/markers/{party['id']}", json={"q": 5})
    assert p1.get(f"/api/maps/{world['map']}").json()["markers"] == []
    assert dm.patch(f"/api/markers/{party['id']}", json={"q": -90}).status_code == 422


def wiki_page(world, title, visibility="players"):
    r = world["dm"].post(f"/api/campaigns/{world['cid']}/wiki", json={"title": title, "visibility": visibility})
    assert r.status_code == 201, r.text
    return r.json()


def test_marker_links_to_wiki_pages(world):
    dm, p1 = world["dm"], world["p1"]
    cell(world, 2, 2, "revealed")
    cell(world, 3, 3, "unknown")
    town = wiki_page(world, "Thornwick")
    secret = wiki_page(world, "The Lich", visibility="dm")
    mk = f"/api/maps/{world['map']}/markers"
    base = {"visibility": "revealed"}
    assert dm.post(mk, json={**base, "q": 2, "r": 2, "label": "Thornwick", "link_page_id": town["id"]}).status_code == 201
    assert dm.post(mk, json={**base, "q": 2, "r": 2, "label": "Crypt", "link_page_id": secret["id"]}).status_code == 201
    # A revealed marker on a fogged hex, and a hidden marker, both linking to the town page.
    dm.post(mk, json={**base, "q": 3, "r": 3, "label": "Town outskirts", "link_page_id": town["id"]})
    dm.post(mk, json={"q": 2, "r": 2, "label": "Smuggler tunnel", "visibility": "dm_only", "link_page_id": town["id"]})

    seen = {m["label"]: m for m in p1.get(f"/api/maps/{world['map']}").json()["markers"]}
    assert seen["Thornwick"]["link_page_title"] == "Thornwick"
    assert seen["Crypt"]["link_page_id"] is None and seen["Crypt"]["link_page_title"] is None
    prev = {m["label"]: m for m in dm.get(f"/api/maps/{world['map']}?as_player=true").json()["markers"]}
    assert prev["Crypt"]["link_page_id"] is None
    full = {m["label"]: m for m in dm.get(f"/api/maps/{world['map']}").json()["markers"]}
    assert full["Crypt"]["link_page_title"] == "The Lich"

    # The page's "On the map" list: players only get markers they could see on the map.
    on_map = f"/api/campaigns/{world['cid']}/markers"
    assert [m["label"] for m in p1.get(on_map, params={"page": town["id"]}).json()] == ["Thornwick"]
    assert {m["label"] for m in dm.get(on_map, params={"page": town["id"]}).json()} == {
        "Thornwick", "Town outskirts", "Smuggler tunnel"}
    # A page players can't read is a 404, so its markers can't be listed either.
    assert p1.get(on_map, params={"page": secret["id"]}).status_code == 404
    # Hiding the whole map hides its markers from the list.
    dm.patch(f"/api/maps/{world['map']}", json={"visible_to_players": False})
    assert p1.get(on_map, params={"page": town["id"]}).json() == []

    # Pages from another campaign are refused, and deleting a page just drops the link.
    other = world["admin"].post("/api/campaigns", json={"name": "Elsewhere"}).json()
    foreign = world["admin"].post(f"/api/campaigns/{other['id']}/wiki", json={"title": "Far", "visibility": "players"})
    r = world["admin"].post(mk, json={**base, "q": 2, "r": 2, "label": "x", "link_page_id": foreign.json()["id"]})
    assert r.status_code == 422
    assert dm.delete(f"/api/wiki/{town['id']}").status_code == 204
    links = {m["label"]: m["link_page_id"] for m in dm.get(f"/api/maps/{world['map']}").json()["markers"]}
    assert links == {"Thornwick": None, "Town outskirts": None, "Smuggler tunnel": None, "Crypt": secret["id"]}
