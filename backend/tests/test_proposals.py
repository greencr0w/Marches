"""Player-proposed adventures that a DM claims."""


def P(w):
    return f"/api/campaigns/{w['cid']}/proposals"


def kinds(u):
    return [n["kind"] for n in u.get("/api/notifications").json()]


def propose(w, who="p1", **kw):
    kw.setdefault("title", "Clear the goblin den")
    r = w[who].post(P(w), json=kw)
    assert r.status_code == 201, r.text
    return r.json()


def test_propose_join_and_claim(party):
    p1, p2, p3, dm = party["p1"], party["p2"], party["p3"], party["dm"]
    prop = propose(party, pitch="Goblins raid the mill road.", destination="Cragmaw", level_min=1, level_max=4,
                   when="weekday evenings", character_id=party["p1c"])
    assert prop["status"] == "open" and prop["i_am_in"] and prop["can_edit"] and not prop["can_decide"]
    assert prop["interested"][0]["character_name"] == "p1-hero"
    assert "proposal.new" in kinds(dm)

    # Others say they're in, with or without a character (one entry each, updatable).
    assert p2.post(f"/api/proposals/{prop['id']}/interest", json={"character_id": party["p1c"]}).status_code == 422
    p2.post(f"/api/proposals/{prop['id']}/interest", json={})
    r = p2.post(f"/api/proposals/{prop['id']}/interest", json={"character_id": party["p2c"]}).json()
    assert [i["character_name"] for i in r["interested"]] == ["p1-hero", "p2-hero"]
    p3.post(f"/api/proposals/{prop['id']}/interest", json={})
    p3.delete(f"/api/proposals/{prop['id']}/interest")
    assert len(dm.get(f"/api/proposals/{prop['id']}").json()["interested"]) == 2

    # Only the author edits; only DMs claim.
    assert p2.patch(f"/api/proposals/{prop['id']}", json={"title": "Mine now"}).status_code == 403
    assert p1.patch(f"/api/proposals/{prop['id']}", json={"level_min": 9}).status_code == 422
    assert p1.post(f"/api/proposals/{prop['id']}/claim").status_code == 403

    c = dm.post(f"/api/proposals/{prop['id']}/claim")
    assert c.status_code == 200, c.text
    claimed = c.json()
    assert claimed["status"] == "claimed" and claimed["decided_by_name"] and claimed["adventure_id"]
    adv = dm.get(f"/api/adventures/{claimed['adventure_id']}").json()
    assert adv["title"] == "Clear the goblin den" and adv["state"] == "draft"
    assert "Goblins raid the mill road." in adv["summary"] and "weekday evenings" in adv["summary"]
    assert adv["level_min"] == 1 and adv["level_max"] == 4 and adv["destination"] == "Cragmaw"
    assert "proposal.claimed" in kinds(p1) and "proposal.claimed" in kinds(p2)
    # Players don't get a link to the DM's draft, and can't act on a claimed proposal.
    assert p1.get(f"/api/proposals/{prop['id']}").json()["adventure_id"] is None
    assert dm.post(f"/api/proposals/{prop['id']}/claim").status_code == 409
    assert p3.post(f"/api/proposals/{prop['id']}/interest", json={}).status_code == 409

    # When the DM publishes it, the proposer and interested players hear about it.
    r = dm.post(f"/api/adventures/{adv['id']}/publish", json={})
    assert r.status_code == 200, r.text
    assert kinds(p1).count("adventure.new") == 1 and kinds(p2).count("adventure.new") == 1
    assert "adventure.new" not in kinds(p3)
    assert p1.get(f"/api/proposals/{prop['id']}").json()["adventure_id"] == adv["id"]


def test_decline_and_withdraw(party):
    p1, p2, dm = party["p1"], party["p2"], party["dm"]
    a = propose(party, title="Storm the castle at level 1")
    b = propose(party, title="Visit my aunt")
    assert p2.post(f"/api/proposals/{a['id']}/decline", json={}).status_code == 403
    d = dm.post(f"/api/proposals/{a['id']}/decline", json={"reason": "Far too deadly"}).json()
    assert d["status"] == "declined" and d["decline_reason"] == "Far too deadly"
    assert "proposal.declined" in kinds(p1)
    assert p2.post(f"/api/proposals/{b['id']}/withdraw").status_code == 403
    assert p1.post(f"/api/proposals/{b['id']}/withdraw").json()["status"] == "withdrawn"
    listed = p1.get(P(party)).json()
    assert {x["status"] for x in listed} == {"declined", "withdrawn"}
    assert p1.get(P(party), params={"status": "open"}).json() == []


def test_limits_and_setting(party, make_user):
    for i in range(5):
        propose(party, title=f"Idea {i}")
    assert party["p1"].post(P(party), json={"title": "One too many"}).status_code == 409
    party["admin"].patch(f"/api/campaigns/{party['cid']}", json={"player_proposals": False})
    assert party["p2"].post(P(party), json={"title": "Nope"}).status_code == 409
    assert party["dm"].post(P(party), json={"title": "DMs can still note ideas"}).status_code == 201
    assert make_user("stranger").get(P(party)).status_code == 404
