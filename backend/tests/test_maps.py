import pytest

from app.modules.maps.hexgrid import axial_to_offset, distance, neighbours, offset_to_axial


@pytest.mark.parametrize("orientation", ["pointy", "flat"])
def test_offset_axial_roundtrip(orientation):
    for col in range(-3, 8):
        for row in range(-3, 8):
            assert axial_to_offset(*offset_to_axial(col, row, orientation), orientation) == (col, row)


def test_neighbours_are_distance_one():
    assert all(distance((2, 3), n) == 1 for n in neighbours(2, 3))


def put(u, world, q, r, tile="forest", **kw):
    return u.put(f"/api/maps/{world['map']}/cells/{q}/{r}", json={"tile_id": world["tiles"][tile], **kw})


def test_player_cannot_place_tiles(world):
    assert put(world["p1"], world, 3, 3).status_code == 403


def test_progressive_reveal(world):
    dm, p1 = world["dm"], world["p1"]
    assert put(dm, world, 3, 3, dm_notes="owlbear lair").status_code == 200
    assert put(dm, world, 4, 3, tile="hills").status_code == 200

    # Placed but fogged: players see nothing; DMs see both with notes.
    assert p1.get(f"/api/maps/{world['map']}").json()["cells"] == []
    dm_view = dm.get(f"/api/maps/{world['map']}").json()
    assert dm_view["is_dm_view"] and len(dm_view["cells"]) == 2
    assert {c["dm_notes"] for c in dm_view["cells"]} == {"owlbear lair", ""}

    r = dm.post(f"/api/maps/{world['map']}/reveal", json={"cells": [{"q": 3, "r": 3}]})
    assert r.status_code == 200 and len(r.json()) == 1

    cells = p1.get(f"/api/maps/{world['map']}").json()["cells"]
    assert [(c["q"], c["r"]) for c in cells] == [(3, 3)]
    assert cells[0]["dm_notes"] is None and cells[0]["revealed_at"]

    # DM preview of the player view matches what players get.
    preview = dm.get(f"/api/maps/{world['map']}?as_player=true").json()
    assert not preview["is_dm_view"] and len(preview["cells"]) == 1


def test_bulk_reveal_skips_dm_only(world):
    dm = world["dm"]
    put(dm, world, 5, 5, visibility="dm_only")
    r = dm.post(f"/api/maps/{world['map']}/reveal", json={"cells": [{"q": 5, "r": 5}]})
    assert r.json() == []
    assert world["p1"].get(f"/api/maps/{world['map']}").json()["cells"] == []


def test_markers_hidden_independently(world):
    dm, p1 = world["dm"], world["p1"]
    put(dm, world, 2, 2, visibility="revealed")
    base = {"q": 2, "r": 2, "kind": "dungeon"}
    dm.post(f"/api/maps/{world['map']}/markers", json={**base, "label": "Hidden crypt", "visibility": "dm_only"})
    dm.post(f"/api/maps/{world['map']}/markers", json={**base, "label": "Old shrine", "visibility": "revealed"})
    # A revealed marker on a fogged hex must not leak the hex.
    put(dm, world, 7, 7)
    dm.post(f"/api/maps/{world['map']}/markers", json={"q": 7, "r": 7, "label": "Tower", "visibility": "revealed"})
    labels = [mk["label"] for mk in p1.get(f"/api/maps/{world['map']}").json()["markers"]]
    assert labels == ["Old shrine"]


def test_out_of_bounds(world):
    assert put(world["dm"], world, -50, 0).status_code == 422


def test_adjacent_placements_and_overwrite(world):
    dm, admin = world["dm"], world["admin"]
    assert put(dm, world, 1, 1).status_code == 200
    assert put(admin, world, 2, 1, tile="plains").status_code == 200
    assert put(admin, world, 1, 1, tile="swamp", rotation=2).status_code == 200
    cells = {(c["q"], c["r"]): c for c in dm.get(f"/api/maps/{world['map']}").json()["cells"]}
    assert len(cells) == 2
    assert cells[(1, 1)]["tile_id"] == world["tiles"]["swamp"] and cells[(1, 1)]["rotation"] == 2


def test_custom_tile_scoped_to_campaign(world):
    dm = world["dm"]
    r = dm.post(f"/api/campaigns/{world['cid']}/tiles",
                json={"key": "crystal", "name": "Crystal field", "category": "Special", "color": "#aaccff"})
    assert r.status_code == 201
    assert world["p1"].post(f"/api/campaigns/{world['cid']}/tiles",
                            json={"key": "x", "name": "x", "category": "x"}).status_code == 403
    assert put(dm, world, 0, 0).status_code == 200
    assert dm.put(f"/api/maps/{world['map']}/cells/0/1", json={"tile_id": r.json()["id"]}).status_code == 200


def test_batch_paint_and_undo(world):
    dm, p1, mid, tiles = world["dm"], world["p1"], world["map"], world["tiles"]
    forest = next(iter(tiles.values()))
    stroke = [{"q": q, "r": 0, "tile_id": forest, "visibility": "revealed"} for q in range(5)]
    r = dm.post(f"/api/maps/{mid}/cells/batch", json={"set": stroke})
    assert r.status_code == 200 and len(r.json()) == 5
    assert len(p1.get(f"/api/maps/{mid}").json()["cells"]) == 5
    # Undo: clear what the stroke placed
    r = dm.post(f"/api/maps/{mid}/cells/batch", json={"clear": [{"q": q, "r": 0} for q in range(5)]})
    assert r.status_code == 200
    assert dm.get(f"/api/maps/{mid}").json()["cells"] == []
    assert p1.post(f"/api/maps/{mid}/cells/batch", json={"set": stroke}).status_code == 403
    assert dm.post(f"/api/maps/{mid}/cells/batch", json={"set": [{"q": 999, "r": 999}]}).status_code == 422


def test_marker_symbols_set_kind_and_size(world):
    dm, p1, mp = world["dm"], world["p1"], world["map"]
    r = dm.post(f"/api/maps/{mp}/markers", json={"q": 3, "r": 3, "label": "Greyhaven", "symbol": "city",
                                                 "visibility": "revealed"})
    assert r.status_code == 201
    city = r.json()
    # The symbol decides the kind, whatever kind was sent.
    assert (city["kind"], city["symbol"]) == ("settlement", "city")
    cave = dm.post(f"/api/maps/{mp}/markers", json={"q": 4, "r": 3, "label": "Wolf cave", "kind": "landmark",
                                                    "symbol": "den"}).json()
    assert (cave["kind"], cave["symbol"]) == ("dungeon", "den")
    assert dm.post(f"/api/maps/{mp}/markers", json={"q": 4, "r": 4, "label": "X", "symbol": "volcano"}).status_code == 422

    # Re-symbolling changes the kind; changing only the kind drops a symbol of another kind.
    m = dm.patch(f"/api/markers/{city['id']}", json={"symbol": "hamlet"}).json()
    assert (m["kind"], m["symbol"]) == ("settlement", "hamlet")
    m = dm.patch(f"/api/markers/{city['id']}", json={"kind": "settlement"}).json()
    assert m["symbol"] == "hamlet"
    m = dm.patch(f"/api/markers/{city['id']}", json={"kind": "landmark"}).json()
    assert (m["kind"], m["symbol"]) == ("landmark", None)
    m = dm.patch(f"/api/markers/{city['id']}", json={"symbol": None, "kind": "poi"}).json()
    assert (m["kind"], m["symbol"]) == ("poi", None)

    # The party keeps its campfire.
    party = dm.post(f"/api/maps/{mp}/markers", json={"q": 5, "r": 5, "label": "Party", "kind": "party",
                                                     "symbol": "camp"}).json()
    assert (party["kind"], party["symbol"]) == ("party", None)

    # Players get the symbol with the marker once it is revealed.
    put(dm, world, 3, 3, tile="hills")
    dm.post(f"/api/maps/{mp}/reveal", json={"cells": [{"q": 3, "r": 3}]})
    dm.patch(f"/api/markers/{city['id']}", json={"symbol": "capital"})
    seen = {mk["label"]: mk for mk in p1.get(f"/api/maps/{mp}").json()["markers"]}
    assert seen["Greyhaven"]["symbol"] == "capital"
