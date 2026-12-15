"""Hub wiki pages, and sessions that record what they changed in the world."""

from tests.test_adventures import create, signup
from tests.test_hubs import hub, lead


def page(w, title, who="dm", **kw):
    r = w[who].post(f"/api/campaigns/{w['cid']}/wiki", json={"title": title, "visibility": "players", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def cell(w, q, r, label, tile="plains"):
    w["dm"].put(f"/api/maps/{w['map']}/cells/{q}/{r}", json={"tile_id": w["tiles"][tile], "label": label})
    return next(c for c in w["dm"].get(f"/api/maps/{w['map']}").json()["cells"] if (c["q"], c["r"]) == (q, r))


def test_hub_lists_its_wiki_pages_by_visibility(party):
    w = party
    town_hex = cell(w, 1, 1, "Brindlemark")
    mayor = page(w, "Mayor Odo", page_type="npc", summary="Jovial, too jovial")
    spy = page(w, "The Whisper", page_type="npc", visibility="dm")
    town = page(w, "Brindlemark", page_type="place", body="Run by [[Mayor Odo]].",
                dm_notes="Watched by [[The Whisper]].")
    guild = page(w, "Ferrymen's Guild", page_type="faction", body="Based in [[Brindlemark]].")
    page(w, "Old Ford Inn", page_type="place", hex_ids=[town_hex["id"]])
    h = hub(w, hex_id=town_hex["id"], wiki_page_id=town["id"], discovered=True)
    assert h["wiki_page_title"] == "Brindlemark"

    dm_view = {p["title"]: p["relation"] for p in w["dm"].get(f"/api/hubs/{h['id']}/pages").json()}
    assert dm_view == {"Brindlemark": "hub", "Mayor Odo": "links_from_hub", "The Whisper": "links_from_hub",
                       "Ferrymen's Guild": "about_hub", "Old Ford Inn": "about_hex"}
    # Players don't get pages about the hub's hex until that hex is revealed
    assert "Old Ford Inn" not in {p["title"] for p in w["p1"].get(f"/api/hubs/{h['id']}/pages").json()}
    w["dm"].post(f"/api/maps/{w['map']}/reveal", json={"cells": [{"q": 1, "r": 1}]})
    p_view = {p["title"]: p["relation"] for p in w["p1"].get(f"/api/hubs/{h['id']}/pages").json()}
    # Players never see DM pages or links only written in DM notes
    assert p_view == {"Brindlemark": "hub", "Mayor Odo": "links_from_hub", "Ferrymen's Guild": "about_hub",
                      "Old Ford Inn": "about_hex"}
    assert mayor["id"] and spy["id"] and guild["id"]

    # A hub page players can't read hides itself and what only it links to
    w["dm"].patch(f"/api/wiki/{town['id']}", json={"visibility": "dm"})
    hidden = w["p1"].get(f"/api/hubs/{h['id']}").json()
    assert hidden["wiki_page_id"] is None and hidden["wiki_page_title"] is None
    assert {p["title"] for p in w["p1"].get(f"/api/hubs/{h['id']}/pages").json()} == {"Old Ford Inn"}

    # Wrong campaign's page is refused
    other = w["admin"].post("/api/campaigns", json={"name": "Elsewhere"}).json()
    foreign = w["admin"].post(f"/api/campaigns/{other['id']}/wiki", json={"title": "X", "visibility": "players"}).json()
    assert w["dm"].patch(f"/api/hubs/{h['id']}", json={"wiki_page_id": foreign["id"]}).status_code == 422


def test_undiscovered_hub_pages_hidden_from_players(party):
    town = page(party, "Saltmere", page_type="place")
    h = hub(party, name="Saltmere", wiki_page_id=town["id"])
    assert party["p1"].get(f"/api/hubs/{h['id']}/pages").status_code == 404


def test_closing_a_session_writes_the_world(party):
    w = party
    dm = w["dm"]
    ww = cell(w, 5, 2, "Witchwood", "forest")
    secret = cell(w, 6, 2, "Lich tower")
    dm.put(f"/api/maps/{w['map']}/cells/6/2", json={"tile_id": w["tiles"]["plains"], "label": "Lich tower",
                                                     "visibility": "dm_only"})
    h = hub(w, name="Thornwick")
    rum = lead(w, "rumour", title="Green lanterns")
    quest = lead(w, "quest", title="Lost caravan")
    hag = page(w, "Old Mother Bramble", page_type="npc")
    dm_npc = page(w, "The Lich", page_type="npc", visibility="dm")
    gated = create(w, title="Lanterns in the dark", prerequisites=[{"kind": "rumour", "id": rum["id"]}])
    a = create(w, title="Into the Witchwood")
    assert signup(w, "p1", a["id"]).status_code == 201
    assert dm.post(f"/api/adventures/{a['id']}/complete", json={}).status_code == 200

    body = {"reveal_hex_ids": [ww["id"]], "discover_hub_ids": [h["id"]], "lead_known_ids": [rum["id"]],
            "quest_status": {quest["id"]: "completed"}, "npcs_met": [hag["id"], dm_npc["id"]]}
    assert w["p1"].post(f"/api/adventures/{a['id']}/outcomes", json=body).status_code == 403
    assert dm.post(f"/api/adventures/{a['id']}/outcomes",
                   json={"reveal_hex_ids": [secret["id"]]}).status_code == 422  # DM-only hex
    r = dm.post(f"/api/adventures/{a['id']}/outcomes", json=body)
    assert r.status_code == 200, r.text
    assert {(o["kind"], o["label"]) for o in r.json()} == {
        ("hex_revealed", "Witchwood"), ("hub_discovered", "Thornwick"), ("lead_known", "Green lanterns"),
        ("quest_status", "Lost caravan"), ("npc_met", "Old Mother Bramble"), ("npc_met", "The Lich")}
    # Recording twice doesn't duplicate
    assert len(dm.post(f"/api/adventures/{a['id']}/outcomes", json=body).json()) == 6

    # The changes really happened
    assert [c["label"] for c in w["p2"].get(f"/api/maps/{w['map']}").json()["cells"]] == ["Witchwood"]
    assert [x["name"] for x in w["p2"].get(f"/api/campaigns/{w['cid']}/hubs").json()] == ["Thornwick"]
    leads = {x["title"]: x for x in w["p2"].get(f"/api/campaigns/{w['cid']}/leads").json()}
    assert set(leads) == {"Green lanterns", "Lost caravan"} and leads["Lost caravan"]["status"] == "completed"
    # ...and unlocked the adventure that needed the rumour
    assert w["p2"].get(f"/api/adventures/{gated['id']}").status_code == 200

    # Players see the session's world changes in its summary, minus the DM-only NPC
    summary = w["p2"].get(f"/api/adventures/{a['id']}/summary").json()
    labels = {o["label"] for o in summary["world"]}
    assert "Old Mother Bramble" in labels and "The Lich" not in labels and "Witchwood" in labels
    ww_item = next(o for o in summary["world"] if o["label"] == "Witchwood")
    assert ww_item["map_id"] == w["map"]

    # Removing a record keeps the change
    oid = next(o["id"] for o in summary["world"] if o["kind"] == "hub_discovered")
    assert dm.delete(f"/api/outcomes/{oid}").status_code == 204
    assert len(w["p2"].get(f"/api/campaigns/{w['cid']}/hubs").json()) == 1


def test_outcomes_need_an_open_or_completed_adventure(party):
    a = create(party, publish="draft")
    r = party["dm"].post(f"/api/adventures/{a['id']}/outcomes", json={})
    assert r.status_code == 409
