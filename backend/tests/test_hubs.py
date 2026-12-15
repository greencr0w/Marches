"""Hub towns, hub DMs, quests and rumours, and the adventure gating they drive."""

from tests.test_adventures import create, notes, signup
from tests.test_discord import FORUM, linked  # noqa: F401  (fixture)


def hub(w, who="dm", **kw):
    r = w[who].post(f"/api/campaigns/{w['cid']}/hubs", json={"name": "Brindlemark", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def lead(w, kind="rumour", who="dm", **kw):
    r = w[who].post(f"/api/campaigns/{w['cid']}/leads", json={"kind": kind, "title": f"A {kind}", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def titles(u, w, **params):
    r = u.get(f"/api/campaigns/{w['cid']}/adventures", params=params)
    assert r.status_code == 200, r.text
    return [a["title"] for a in r.json()]


def discover(w, hub_id, on=True, who="dm"):
    r = w[who].post(f"/api/hubs/{hub_id}/discovery", json={"discovered": on})
    assert r.status_code == 200, r.text
    return r.json()


def test_undiscovered_hub_hides_itself_and_its_adventures(party):
    h = hub(party, summary="A walled market town", dm_notes="the mayor is a doppelganger")
    a = create(party, title="Trouble at Brindlemark", hub_id=h["id"])
    create(party, title="Ungated jaunt")

    # Players: neither the hub nor its adventure, anywhere
    assert party["p1"].get(f"/api/campaigns/{party['cid']}/hubs").json() == []
    assert party["p1"].get(f"/api/hubs/{h['id']}").status_code == 404
    assert titles(party["p1"], party) == ["Ungated jaunt"]
    assert party["p1"].get(f"/api/adventures/{a['id']}").status_code == 404
    assert signup(party, "p1", a["id"]).status_code == 404

    # DMs see it, flagged as hidden, with the unmet gate
    dm_view = party["dm"].get(f"/api/adventures/{a['id']}").json()
    assert dm_view["visible_to_players"] is False and dm_view["hub_name"] == "Brindlemark"
    assert dm_view["prerequisites"] == [{"kind": "hub", "id": h["id"], "label": "Brindlemark", "met": False}]

    discover(party, h["id"])
    hubs = party["p1"].get(f"/api/campaigns/{party['cid']}/hubs").json()
    assert [x["name"] for x in hubs] == ["Brindlemark"]
    assert hubs[0]["dm_notes"] == "" and hubs[0]["open_adventures"] == 1  # DM notes never leak
    assert sorted(titles(party["p1"], party)) == ["Trouble at Brindlemark", "Ungated jaunt"]
    assert titles(party["p1"], party, hub_id=h["id"]) == ["Trouble at Brindlemark"]
    p_view = party["p1"].get(f"/api/adventures/{a['id']}").json()
    assert p_view["prerequisites"] == [] and p_view["visible_to_players"] is True
    assert signup(party, "p1", a["id"]).status_code == 201


def test_prerequisites_hex_rumour_and_quest(party):
    w = party
    dm = w["dm"]
    dm.put(f"/api/maps/{w['map']}/cells/4/4", json={"tile_id": w["tiles"]["forest"], "label": "Witchwood"})
    cell = next(c for c in dm.get(f"/api/maps/{w['map']}").json()["cells"] if c["q"] == 4)
    rum = lead(w, "rumour", title="Lights in the Witchwood")
    quest = lead(w, "quest", title="Find the lost caravan", known=True)
    a = create(w, title="Into the Witchwood", prerequisites=[
        {"kind": "hex", "id": cell["id"]}, {"kind": "rumour", "id": rum["id"]},
        {"kind": "quest_done", "id": quest["id"]},
    ])
    gates = {p["kind"]: p["met"] for p in dm.get(f"/api/adventures/{a['id']}").json()["prerequisites"]}
    assert gates == {"hex": False, "rumour": False, "quest_done": False}

    # Players only see known leads, never DM notes
    assert [x["title"] for x in w["p1"].get(f"/api/campaigns/{w['cid']}/leads").json()] == ["Find the lost caravan"]

    dm.post(f"/api/maps/{w['map']}/reveal", json={"cells": [{"q": 4, "r": 4}]})
    dm.patch(f"/api/leads/{rum['id']}", json={"known": True})
    assert "Into the Witchwood" not in titles(w["p1"], w)  # quest not yet completed
    r = dm.patch(f"/api/leads/{quest['id']}", json={"status": "completed"})
    assert r.status_code == 200 and r.json()["status"] == "completed"
    assert "Into the Witchwood" in titles(w["p1"], w)

    # Rumours have no quest status; prerequisites must be this campaign's and the right kind
    assert dm.patch(f"/api/leads/{rum['id']}", json={"status": "completed"}).status_code == 422
    bad = dm.patch(f"/api/adventures/{a['id']}", json={"prerequisites": [{"kind": "quest", "id": rum["id"]}]})
    assert bad.status_code == 422


def test_dm_override_and_existing_signups_stay_visible(party):
    h = hub(party)
    a = create(party, title="Secret job", hub_id=h["id"])
    r = party["dm"].patch(f"/api/adventures/{a['id']}", json={"gate_override": True})
    assert r.status_code == 200 and r.json()["visible_to_players"] is True
    assert "Secret job" in titles(party["p1"], party)
    p_view = party["p1"].get(f"/api/adventures/{a['id']}").json()
    assert p_view["gate_override"] is False and p_view["prerequisites"] == []  # no gate details for players
    assert signup(party, "p1", a["id"]).status_code == 201

    # Turning the override off hides it again, except from players already signed up
    party["dm"].patch(f"/api/adventures/{a['id']}", json={"gate_override": False})
    assert "Secret job" not in titles(party["p2"], party)
    assert "Secret job" in titles(party["p1"], party)
    assert party["p1"].get(f"/api/adventures/{a['id']}").status_code == 200


def test_hidden_again_and_hex_auto_discovery(party):
    w = party
    dm = w["dm"]
    dm.put(f"/api/maps/{w['map']}/cells/2/3", json={"tile_id": w["tiles"]["plains"], "label": "Brindlemark"})
    cell = next(c for c in dm.get(f"/api/maps/{w['map']}").json()["cells"] if (c["q"], c["r"]) == (2, 3))
    h = hub(w, hex_id=cell["id"])
    assert w["p1"].get(f"/api/campaigns/{w['cid']}/hubs").json() == []
    dm.post(f"/api/maps/{w['map']}/reveal", json={"cells": [{"q": 2, "r": 3}]})
    found = w["p1"].get(f"/api/campaigns/{w['cid']}/hubs").json()
    assert [x["name"] for x in found] == ["Brindlemark"] and found[0]["hex_id"] == cell["id"]

    # A DM hiding it again turns off auto-discovery, so the revealed hex doesn't undo that
    out = discover(w, h["id"], on=False)
    assert out["discovered"] is False and out["discover_with_hex"] is False
    assert w["p1"].get(f"/api/campaigns/{w['cid']}/hubs").json() == []


def test_hub_dms_own_their_hub_and_admins_override(party, make_user):
    w = party
    dm2 = make_user("dm2")
    dm2.post("/api/campaigns/join", json={"code": w["admin"].get(f"/api/campaigns/{w['cid']}").json()["join_code"]})
    w["admin"].patch(f"/api/campaigns/{w['cid']}/members/{dm2.user['id']}", json={"role": "dm"})
    w["dm2"] = dm2

    h = hub(w)  # created by dm, who becomes its hub DM
    assert [d["name"] for d in h["dms"]] == ["dungeonmaster"]
    assert dm2.patch(f"/api/hubs/{h['id']}", json={"summary": "x"}).status_code == 403
    assert dm2.post(f"/api/hubs/{h['id']}/discovery", json={"discovered": True}).status_code == 403
    assert w["dm"].patch(f"/api/hubs/{h['id']}", json={"summary": "Market town"}).status_code == 200
    # Hub quests belong to the hub's DMs
    assert dm2.post(f"/api/campaigns/{w['cid']}/leads",
                    json={"kind": "quest", "title": "x", "hub_id": h["id"]}).status_code == 403
    q = lead(w, "quest", hub_id=h["id"])
    assert dm2.patch(f"/api/leads/{q['id']}", json={"known": True}).status_code == 403

    # Only admins choose hub DMs; players can't; admins can do anything
    assert w["dm"].put(f"/api/hubs/{h['id']}/dms", json={"user_ids": [dm2.user["id"]]}).status_code == 403
    assert w["admin"].put(f"/api/hubs/{h['id']}/dms", json={"user_ids": [w["p1"].user["id"]]}).status_code == 422
    r = w["admin"].put(f"/api/hubs/{h['id']}/dms", json={"user_ids": [dm2.user["id"]]})
    assert [d["name"] for d in r.json()["dms"]] == ["dm2"]
    assert dm2.patch(f"/api/leads/{q['id']}", json={"known": True}).status_code == 200
    assert w["dm"].patch(f"/api/hubs/{h['id']}", json={"summary": "y"}).status_code == 403
    assert w["admin"].patch(f"/api/hubs/{h['id']}", json={"summary": "z"}).status_code == 200
    assert w["p1"].post(f"/api/campaigns/{w['cid']}/hubs", json={"name": "Mine"}).status_code == 403


def test_cannot_delete_a_gate_that_upcoming_adventures_need(party):
    h = hub(party)
    rum = lead(party)
    a = create(party, hub_id=h["id"], prerequisites=[{"kind": "rumour", "id": rum["id"]}])
    assert party["dm"].delete(f"/api/hubs/{h['id']}").status_code == 409
    assert party["dm"].delete(f"/api/leads/{rum['id']}").status_code == 409
    party["dm"].post(f"/api/adventures/{a['id']}/cancel", json={})
    assert party["dm"].delete(f"/api/leads/{rum['id']}").status_code == 204
    assert party["dm"].delete(f"/api/hubs/{h['id']}").status_code == 204


def test_alerts_wait_until_the_adventure_is_unlocked(party):
    for p in ("p1", "p2"):
        assert party[p].put(f"/api/campaigns/{party['cid']}/my-settings", json={"notify_new_adventures": True}).status_code == 200
    h = hub(party)
    create(party, title="Gated", hub_id=h["id"])
    assert "adventure.new" not in notes(party["p1"])
    discover(party, h["id"])
    assert "adventure.new" in notes(party["p1"]) and "adventure.new" in notes(party["p2"])
    # ...and only once
    discover(party, h["id"], on=False)
    discover(party, h["id"])
    assert notes(party["p1"]).count("adventure.new") == 1


def test_discord_forum_post_waits_for_discovery(linked):  # noqa: F811
    bot = linked["bot"]
    bot.ack(items=[{"id": i["id"], "ok": True} for i in bot.outbox()["items"]])
    h = hub(linked)
    a = create(linked, title="Gated", hub_id=h["id"])
    posts = [i for i in bot.outbox()["items"] if i.get("channel_id") == FORUM or i.get("forum_id") == FORUM]
    assert posts == []
    # The bot can't read it on a player's behalf either
    assert bot.get(f"/api/adventures/{a['id']}", as_=linked["p1_did"]).status_code == 404
    discover(linked, h["id"])
    items = bot.outbox()["items"]
    assert any(a["id"] in str(i) for i in items)
