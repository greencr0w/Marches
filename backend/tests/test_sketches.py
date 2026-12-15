"""Player cartography: what players may draw, who sees it, and that fog of war never leaks."""

import pytest


def cell(u, world, q, r, vis="revealed", **kw):
    r_ = u.put(f"/api/maps/{world['map']}/cells/{q}/{r}", json={"tile_id": world["tiles"]["forest"],
                                                               "visibility": vis, **kw})
    assert r_.status_code == 200, r_.text


@pytest.fixture
def explored(world):
    """A revealed row of hexes (2..5, 3), a fogged hex (6, 3) and a DM-only hex (7, 3)."""
    dm = world["dm"]
    for q in range(2, 6):
        cell(dm, world, q, 3)
    cell(dm, world, 6, 3, vis="unknown")
    cell(dm, world, 7, 3, vis="dm_only")
    return world


def sketch(u, world, **kw):
    body = {"kind": "route", "label": "Old road", "points": [[2, 3], [3, 3], [4, 3]], **kw}
    return u.post(f"/api/maps/{world['map']}/sketches", json=body)


def listing(u, world, **params):
    r = u.get(f"/api/maps/{world['map']}/sketches", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_players_draw_only_on_explored_hexes(explored):
    w, p1 = explored, explored["p1"]
    assert sketch(p1, w).status_code == 201
    # Fogged, DM-only and empty hexes all give the same refusal, so nothing can be probed.
    for point in ([6, 3], [7, 3], [9, 9]):
        r = sketch(p1, w, kind="site", label="Lair?", points=[point])
        assert r.status_code == 422
        assert r.json()["detail"] == "You can only draw on hexes your party has explored"
    route_into_fog = sketch(p1, w, points=[[4, 3], [5, 3], [6, 3]])
    assert route_into_fog.status_code == 422


def test_route_and_site_shapes(explored):
    w, p1 = explored, explored["p1"]
    assert sketch(p1, w, points=[[2, 3]]).status_code == 422  # a route needs two hexes
    assert sketch(p1, w, points=[[2, 3], [4, 3]]).status_code == 422  # with no gaps
    assert sketch(p1, w, kind="site", points=[[2, 3], [3, 3]]).status_code == 422
    assert sketch(p1, w, kind="site", points=[[2, 3]]).status_code == 201


def test_drafts_are_private_and_review_flow(explored):
    w, dm, p1, p2 = explored, explored["dm"], explored["p1"], explored["p2"]
    s = sketch(p1, w, note="we followed the cart tracks").json()
    assert s["status"] == "draft" and s["mine"] and s["author_name"]

    # A draft is the author's alone; DMs don't see it either.
    assert listing(p2, w) == []
    assert listing(dm, w) == []
    assert dm.post(f"/api/sketches/{s['id']}/review", json={"accept": True}).status_code == 404

    assert p1.post(f"/api/sketches/{s['id']}/submit").json()["status"] == "submitted"
    # Waiting for review: the DM sees it, other players still don't.
    assert [x["id"] for x in listing(dm, w)] == [s["id"]]
    assert listing(p2, w) == []
    # Players can't review, and can't change something under review.
    assert p2.post(f"/api/sketches/{s['id']}/review", json={"accept": True}).status_code == 404
    assert p1.post(f"/api/sketches/{s['id']}/review", json={"accept": True}).status_code == 403
    assert p1.patch(f"/api/sketches/{s['id']}", json={"label": "x"}).status_code == 409

    r = dm.post(f"/api/sketches/{s['id']}/review", json={"accept": False, "note": "That road ends at the river"})
    assert r.json()["status"] == "rejected"
    mine = listing(p1, w)[0]
    assert mine["review_note"] == "That road ends at the river"
    notes = p1.get("/api/notifications").json()
    assert any("sent back" in n["text"] for n in notes)

    # Editing a rejected sketch makes it a draft again; resubmit; accept.
    assert p1.patch(f"/api/sketches/{s['id']}", json={"points": [[3, 3], [4, 3], [5, 3]]}).json()["status"] == "draft"
    p1.post(f"/api/sketches/{s['id']}/submit")
    dm.post(f"/api/sketches/{s['id']}/review", json={"accept": True, "note": "private DM remark"})
    seen = listing(p2, w)
    assert len(seen) == 1 and seen[0]["status"] == "accepted" and not seen[0]["mine"]
    assert seen[0]["review_note"] == ""  # only the author and DMs read review notes
    assert seen[0]["points"] == [[3, 3], [4, 3], [5, 3]]


def test_withdraw_and_delete(explored):
    w, dm, p1, p2 = explored, explored["dm"], explored["p1"], explored["p2"]
    s = sketch(p1, w, submit=True).json()
    assert s["status"] == "submitted"
    assert p1.post(f"/api/sketches/{s['id']}/submit", params={"withdraw": True}).json()["status"] == "draft"
    p1.post(f"/api/sketches/{s['id']}/submit")
    assert p2.delete(f"/api/sketches/{s['id']}").status_code == 404
    assert dm.delete(f"/api/sketches/{s['id']}").status_code == 204
    assert listing(p1, w) == []


def test_refogged_hexes_are_clipped(explored):
    """A DM re-fogs part of an accepted route: players get only the part they can still see."""
    w, dm, p1, p2 = explored, explored["dm"], explored["p1"], explored["p2"]
    route = sketch(p1, w, submit=True, points=[[2, 3], [3, 3], [4, 3], [5, 3]]).json()
    site = sketch(p1, w, submit=True, kind="site", label="Cave?", points=[[5, 3]]).json()
    for s in (route, site):
        dm.post(f"/api/sketches/{s['id']}/review", json={"accept": True})

    dm.post(f"/api/maps/{w['map']}/reveal", json={"cells": [{"q": 5, "r": 3}], "reveal": False})
    seen = {x["label"]: x for x in listing(p2, w)}
    assert set(seen) == {"Old road"}
    assert seen["Old road"]["points"] == [[2, 3], [3, 3], [4, 3]]
    # The author is clipped the same way, and can't fetch the hidden site directly either.
    assert {x["label"] for x in listing(p1, w)} == {"Old road"}
    assert p1.patch(f"/api/sketches/{site['id']}", json={"label": "x"}).status_code in (404, 409)
    # The DM still sees everything, and the player preview matches the players.
    assert len(listing(dm, w)) == 2
    assert {x["label"] for x in listing(dm, w, as_player=True)} == {"Old road"}


def test_hidden_map_sketches_are_hidden(explored):
    w, admin, p1 = explored, explored["admin"], explored["p1"]
    sketch(p1, w, submit=True)
    admin.patch(f"/api/maps/{w['map']}", json={"visible_to_players": False})
    assert p1.get(f"/api/maps/{w['map']}/sketches").status_code == 404
    assert sketch(p1, w).status_code == 404


def test_accepted_site_becomes_marker(explored):
    w, dm, p1, p2 = explored, explored["dm"], explored["p1"], explored["p2"]
    site = sketch(p1, w, submit=True, kind="site", label="Wolf den", note="howling at night", points=[[4, 3]]).json()
    route = sketch(p1, w, submit=True).json()
    assert dm.post(f"/api/sketches/{route['id']}/review", json={"accept": True, "make_marker": "poi"}).status_code == 422
    r = dm.post(f"/api/sketches/{site['id']}/review", json={"accept": True, "make_marker": "dungeon"})
    assert r.status_code == 200
    markers = p2.get(f"/api/maps/{w['map']}").json()["markers"]
    assert [(m["label"], m["kind"], m["q"], m["r"]) for m in markers] == [("Wolf den", "dungeon", 4, 3)]


def test_dm_can_draw_anywhere_on_the_map(explored):
    w, dm = explored, explored["dm"]
    assert sketch(dm, w, kind="site", label="Bandits", points=[[7, 3]]).status_code == 201
    assert sketch(dm, w, kind="site", label="Off map", points=[[-90, 3]]).status_code == 422
