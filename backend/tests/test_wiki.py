def W(world):
    return f"/api/campaigns/{world['cid']}/wiki"


def page(u, world, **kw):
    kw.setdefault("visibility", "players")
    r = u.post(W(world), json=kw)
    assert r.status_code == 201, r.text
    return r.json()


def titles(u, world, **params):
    return {p["title"] for p in u.get(W(world), params=params).json()}


def test_only_dms_write(world):
    p1, dm = world["p1"], world["dm"]
    assert p1.post(W(world), json={"title": "My idea"}).status_code == 403
    p = page(dm, world, title="Mayor Gundren")
    assert p1.patch(f"/api/wiki/{p['id']}", json={"title": "x"}).status_code == 403
    assert p1.delete(f"/api/wiki/{p['id']}").status_code == 403
    assert p1.get(f"/api/wiki/{p['id']}").json()["can_edit"] is False


def test_visibility_levels(world):
    dm, admin, p1 = world["dm"], world["admin"], world["p1"]
    pub = page(dm, world, title="Phandalin", dm_notes="The mayor takes bribes")
    secret = page(dm, world, title="The Black Spider", visibility="dm")
    draft = page(dm, world, title="Half-finished", visibility="draft")

    assert titles(p1, world) == {"Phandalin"}
    assert titles(dm, world) == {"Phandalin", "The Black Spider", "Half-finished"}
    # Drafts are their author's alone, even from other DMs and admins.
    assert titles(admin, world) == {"Phandalin", "The Black Spider"}
    assert admin.get(f"/api/wiki/{draft['id']}").status_code == 404

    assert p1.get(f"/api/wiki/{secret['id']}").status_code == 404
    assert p1.get(f"/api/wiki/{draft['id']}").status_code == 404
    seen = p1.get(f"/api/wiki/{pub['id']}").json()
    assert seen["dm_notes"] is None and seen["edit_body"] is None
    assert dm.get(f"/api/wiki/{pub['id']}").json()["dm_notes"] == "The mayor takes bribes"

    # Publishing and unpublishing take effect at once.
    dm.patch(f"/api/wiki/{secret['id']}", json={"visibility": "players"})
    assert "The Black Spider" in titles(p1, world)
    dm.patch(f"/api/wiki/{pub['id']}", json={"visibility": "dm"})
    assert "Phandalin" not in titles(p1, world)


def test_other_campaigns_cannot_see(world, make_user):
    outsider = make_user("outsider")
    p = page(world["dm"], world, title="Townsfolk")
    assert outsider.get(W(world)).status_code == 404
    assert outsider.get(f"/api/wiki/{p['id']}").status_code == 404


def test_links_survive_renames_and_hide_secrets(world):
    dm, p1 = world["dm"], world["p1"]
    page(dm, world, title="The Black Spider", visibility="dm")
    town = page(dm, world, title="Phandalin")
    hero = p1.post(f"/api/campaigns/{world['cid']}/characters", json={"name": "Sildar"}).json()
    dm.post(f"/api/characters/{hero['id']}/decide", json={"decision": "approve"})
    tavern = page(dm, world, title="Stonehill Inn",
                  body="In [[Phandalin]]. Run by [[@Sildar|old Sildar]]. Secretly [[The Black Spider|a spy]]. See [[Nowhere]].")

    assert f"[[page:{town['id']}]]" in tavern["body"]
    assert f"[[character:{hero['id']}|old Sildar]]" in tavern["body"]
    assert tavern["unresolved"] == ["Nowhere"]

    dm.patch(f"/api/wiki/{town['id']}", json={"title": "Phandalin Village"})
    t = dm.get(f"/api/wiki/{tavern['id']}").json()
    assert "[[Phandalin Village]]" in t["edit_body"]
    assert "[[The Black Spider|a spy]]" in t["edit_body"]
    assert {r["name"] for r in t["refs"]} >= {"Phandalin Village", "Sildar", "The Black Spider"}

    # Players get refs only for what they can see: the DM-only page's title never reaches them.
    seen = p1.get(f"/api/wiki/{tavern['id']}").json()
    names = {r["name"] for r in seen["refs"]}
    assert "Phandalin Village" in names and "The Black Spider" not in names
    assert seen["unresolved"] == []

    # Backlinks: the town lists the inn; the DM-only page's backlinks don't leak to players.
    assert [b["title"] for b in p1.get(f"/api/wiki/{town['id']}").json()["backlinks"]] == ["Stonehill Inn"]
    assert titles(p1, world, links_to=f"character:{hero['id']}") == {"Stonehill Inn"}

    # Creating the wanted page makes the old [[Nowhere]] link work.
    nowhere = page(dm, world, title="Nowhere")
    assert f"[[page:{nowhere['id']}]]" in dm.get(f"/api/wiki/{tavern['id']}").json()["body"]


def test_backlinks_from_hidden_pages_stay_hidden(world):
    dm, p1 = world["dm"], world["p1"]
    town = page(dm, world, title="Phandalin")
    page(dm, world, title="Plot", visibility="dm", body="Burn [[Phandalin]] down")
    assert dm.get(f"/api/wiki/{town['id']}").json()["backlinks"][0]["title"] == "Plot"
    assert p1.get(f"/api/wiki/{town['id']}").json()["backlinks"] == []
    assert titles(p1, world, links_to=f"page:{town['id']}") == set()
    g = p1.get(f"{W(world)}/graph").json()
    assert [n["title"] for n in g["nodes"]] == ["Phandalin"] and g["edges"] == []


def test_hex_links_respect_fog(world):
    dm, p1 = world["dm"], world["p1"]
    m, forest = world["map"], world["tiles"]["forest"]
    shown = dm.put(f"/api/maps/{m}/cells/1/1", json={"tile_id": forest, "visibility": "revealed"}).json()
    fog = dm.put(f"/api/maps/{m}/cells/2/2", json={"tile_id": forest}).json()
    p = page(dm, world, title="Neverwinter Wood", page_type="place", hex_ids=[shown["id"], fog["id"]])
    assert len(p["hex_ids"]) == 2
    seen = p1.get(f"/api/wiki/{p['id']}").json()
    assert seen["hex_ids"] == [shown["id"]]
    assert all(r["id"] != fog["id"] for r in seen["refs"])
    assert titles(p1, world, links_to=f"hex:{shown['id']}") == {"Neverwinter Wood"}


def test_titles_unique_and_folders(world):
    dm, p1 = world["dm"], world["p1"]
    folder = page(dm, world, title="People", page_type="folder")
    npc = page(dm, world, title="Toblen", page_type="npc", parent_id=folder["id"], category="Townsfolk",
               attributes={"Race": "Human", " ": "ignored"})
    assert npc["attributes"] == {"Race": "Human"}
    assert dm.post(W(world), json={"title": "toblen"}).status_code == 409
    assert dm.patch(f"/api/wiki/{folder['id']}", json={"title": "TOBLEN"}).status_code == 409
    assert dm.patch(f"/api/wiki/{folder['id']}", json={"parent_id": npc["id"]}).status_code == 422
    assert [c["title"] for c in p1.get(f"/api/wiki/{folder['id']}").json()["children"]] == ["Toblen"]
    assert p1.get(f"{W(world)}/categories").json() == ["Townsfolk"]

    # A hidden folder doesn't reveal itself through a visible child's parent id.
    dm.patch(f"/api/wiki/{folder['id']}", json={"visibility": "dm"})
    assert p1.get(f"/api/wiki/{npc['id']}").json()["parent_id"] is None


def test_search(world):
    dm, p1 = world["dm"], world["p1"]
    page(dm, world, title="Cragmaw Castle", body="Goblins hold the ruined keep", dm_notes="King Grol is here")
    page(dm, world, title="Wave Echo Cave", visibility="dm", body="The forge of spells and goblins")
    assert titles(p1, world, q="goblins") == {"Cragmaw Castle"}
    assert titles(dm, world, q="goblins") == {"Cragmaw Castle", "Wave Echo Cave"}
    assert titles(p1, world, q="Grol") == set()  # DM notes are not searchable by players
    assert titles(dm, world, q="Grol") == {"Cragmaw Castle"}
    assert titles(p1, world, q="cragm") == {"Cragmaw Castle"}  # title prefixes match too


def test_history_compare_restore(world):
    dm, p1 = world["dm"], world["p1"]
    p = page(dm, world, title="Agatha", body="A banshee.", visibility="dm")
    dm.patch(f"/api/wiki/{p['id']}", json={"body": "A banshee who knows spells.", "note": "more detail"})
    r = dm.patch(f"/api/wiki/{p['id']}", json={"body": "Gone.", "visibility": "players", "base_revision": 2})
    assert r.json()["revision"] == 3
    # A stale editor can't silently overwrite.
    assert dm.patch(f"/api/wiki/{p['id']}", json={"body": "x", "base_revision": 2}).status_code == 409

    revs = dm.get(f"/api/wiki/{p['id']}/revisions").json()
    assert [r["number"] for r in revs] == [3, 2, 1] and revs[1]["note"] == "more detail"
    assert dm.get(f"/api/wiki/{p['id']}/revisions/1").json()["snapshot"]["body"] == "A banshee."

    # History is DM-only: old revisions can hold text from when the page was secret.
    assert p1.get(f"/api/wiki/{p['id']}/revisions").status_code == 403
    assert p1.get(f"/api/wiki/{p['id']}/revisions/1").status_code == 403
    assert p1.post(f"/api/wiki/{p['id']}/revisions/1/restore").status_code == 403

    restored = dm.post(f"/api/wiki/{p['id']}/revisions/2/restore").json()
    assert restored["revision"] == 4 and restored["body"] == "A banshee who knows spells."
    assert restored["visibility"] == "dm"  # restoring brings back the old visibility too
    assert p1.get(f"/api/wiki/{p['id']}").status_code == 404


def test_player_updated_at_ignores_dm_notes(world):
    dm = world["dm"]
    p = page(dm, world, title="Harbin Wester")
    first = dm.get(f"/api/wiki/{p['id']}").json()
    from sqlalchemy import text

    from app.core.db import get_engine

    def stamp():
        with get_engine().connect() as c:
            return c.execute(text("select player_updated_at from wiki_pages where id=:i"), {"i": p["id"]}).scalar()

    t1 = stamp()
    assert t1 is not None
    dm.patch(f"/api/wiki/{p['id']}", json={"dm_notes": "coward"})
    assert stamp() == t1
    dm.patch(f"/api/wiki/{p['id']}", json={"summary": "Townmaster"})
    assert stamp() > t1
    assert first["revision"] == 1


def test_links_in_dm_notes_stay_secret(world):
    dm, p1 = world["dm"], world["p1"]
    cult = page(dm, world, title="The Ash Cult")
    town = page(dm, world, title="Oakhurst", body="A quiet town.", dm_notes="The mayor pays [[The Ash Cult]].")
    assert f"[[page:{cult['id']}]]" in dm.get(f"/api/wiki/{town['id']}").json()["dm_notes"]
    assert "[[The Ash Cult]]" in dm.get(f"/api/wiki/{town['id']}").json()["edit_dm_notes"]
    # DMs see the link everywhere; players see no trace of it.
    assert [b["title"] for b in dm.get(f"/api/wiki/{cult['id']}").json()["backlinks"]] == ["Oakhurst"]
    assert p1.get(f"/api/wiki/{cult['id']}").json()["backlinks"] == []
    assert titles(p1, world, links_to=f"page:{cult['id']}") == set()
    assert p1.get(f"{W(world)}/graph").json()["edges"] == []
    seen = p1.get(f"/api/wiki/{town['id']}").json()
    assert seen["refs"] == [] and seen["edit_dm_notes"] is None

    # A wanted link in DM notes starts working when the page is written.
    later = page(dm, world, title="Harbour", dm_notes="Smugglers use [[The Old Pier]].")
    pier = page(dm, world, title="The Old Pier")
    assert f"[[page:{pier['id']}]]" in dm.get(f"/api/wiki/{later['id']}").json()["dm_notes"]
