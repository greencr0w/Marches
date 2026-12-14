def J(world):
    return f"/api/campaigns/{world['cid']}/journal"


def titles(u, world, **params):
    return {e["title"] for e in u.get(J(world), params=params).json()}


def test_recollection_moderation(world):
    dm, p1, p2 = world["dm"], world["p1"], world["p2"]
    e = p1.post(J(world), json={"title": "We met a goblin king", "body": "He lied, I think."}).json()
    assert e["status"] == "submitted"

    assert titles(p2, world) == set()  # unverified notes aren't shared yet
    assert titles(p1, world) == {"We met a goblin king"}  # author sees own
    assert dm.get(J(world), params={"status": "submitted"}).json()[0]["can_review"] is True

    r = dm.post(f"/api/journal/{e['id']}/review", json={"decision": "approve", "note": "Canon."})
    assert r.json()["status"] == "approved"
    assert titles(p2, world) == {"We met a goblin king"}

    # Editing an approved note sends it back for review.
    r = p1.patch(f"/api/journal/{e['id']}", json={"body": "He definitely lied."})
    assert r.json()["status"] == "submitted"
    assert titles(p2, world) == set()


def test_drafts_are_private(world):
    world["p1"].post(J(world), json={"title": "half-written", "submit": False})
    assert titles(world["dm"], world) == set()
    assert titles(world["p1"], world) == {"half-written"}


def test_dm_layers(world):
    dm, p1 = world["dm"], world["p1"]
    assert dm.post(J(world), json={"kind": "official", "title": "Session 1 recap"}).json()["status"] == "approved"
    dm.post(J(world), json={"kind": "dm_private", "title": "The king is a doppelganger"})
    assert titles(p1, world) == {"Session 1 recap"}
    assert titles(dm, world) == {"Session 1 recap", "The king is a doppelganger"}
    assert p1.post(J(world), json={"kind": "official", "title": "I'm canon now"}).status_code == 403

    secret = dm.get(J(world), params={"kind": "dm_private"}).json()[0]
    assert p1.get(f"/api/journal/{secret['id']}").status_code == 404


def test_dm_cannot_rewrite_player_notes(world):
    e = world["p1"].post(J(world), json={"title": "mine"}).json()
    assert world["dm"].patch(f"/api/journal/{e['id']}", json={"title": "edited"}).status_code == 403


def test_hex_links_respect_visibility(world):
    dm, p1 = world["dm"], world["p1"]
    m = world["map"]
    forest = world["tiles"]["forest"]
    shown = dm.put(f"/api/maps/{m}/cells/1/1", json={"tile_id": forest, "visibility": "revealed"}).json()
    hidden = dm.put(f"/api/maps/{m}/cells/2/2", json={"tile_id": forest}).json()

    # Players can't link (or discover) a fogged hex.
    assert p1.post(J(world), json={"title": "x", "hex_ids": [hidden["id"]]}).status_code == 422

    e = dm.post(J(world), json={"kind": "official", "title": "Into the woods",
                                "hex_ids": [shown["id"], hidden["id"]]}).json()
    assert len(e["hex_ids"]) == 2
    seen = p1.get(f"/api/journal/{e['id']}").json()
    assert seen["hex_ids"] == [shown["id"]]
    assert titles(p1, world, hex_id=shown["id"]) == {"Into the woods"}


def test_search(world):
    world["dm"].post(J(world), json={"kind": "official", "title": "Blackwater", "body": "the drowned bell"})
    assert titles(world["p1"], world, q="drowned") == {"Blackwater"}
