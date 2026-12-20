"""Lines and veils, members' private limits, content notes and concerns raised with admins."""

from tests.test_adventures import create, notes, signup


def test_table_safety_and_limits(party):
    admin, dm, p1, p2 = party["admin"], party["dm"], party["p1"], party["p2"]
    cid = party["cid"]
    body = {"lines": ["Harm to children", " harm to  children "], "veils": ["Torture"], "tools": "Use the X-card.",
            "content_notes": ["Spiders", "Body horror", "Undead"]}
    assert dm.put(f"/api/campaigns/{cid}/safety", json=body).status_code == 403
    r = admin.put(f"/api/campaigns/{cid}/safety", json=body)
    assert r.status_code == 200 and r.json()["lines"] == ["Harm to children"]
    assert p1.get(f"/api/campaigns/{cid}/safety").json()["tools"] == "Use the X-card."

    assert p1.put(f"/api/campaigns/{cid}/my-safety", json={"lines": ["Spiders"], "note": "Arachnophobe"}).status_code == 200
    p2.put(f"/api/campaigns/{cid}/my-safety", json={"veils": ["Undead"]})
    assert p1.get(f"/api/campaigns/{cid}/my-safety").json()["lines"] == ["Spiders"]

    spiders = create(party, title="Web of the spider queen", content_notes=["spiders", "Undead"])
    calm = create(party, title="Tea with the baron")
    assert spiders["content_notes"] == ["Undead", "spiders"]
    # The player is warned about their own lines and can hide those adventures.
    mine = p1.get(f"/api/adventures/{spiders['id']}").json()
    assert mine["my_line_matches"] == ["spiders"]
    titles = [a["title"] for a in p1.get(f"/api/campaigns/{cid}/adventures?avoid_my_lines=true").json()]
    assert calm["title"] in titles and spiders["title"] not in titles
    assert len(p2.get(f"/api/campaigns/{cid}/adventures?avoid_my_lines=true").json()) == 2

    # The DM sees the party's limits and the clash; players don't.
    signup(party, "p1", spiders["id"])
    signup(party, "p2", spiders["id"])
    assert p1.get(f"/api/adventures/{spiders['id']}/party-safety").status_code == 403
    ps = dm.get(f"/api/adventures/{spiders['id']}/party-safety").json()
    assert ps["conflicts"] == ["spiders"]
    assert {m["name"]: m["lines"] for m in ps["members"]} == {"player1": ["Spiders"], "player2": []}

    # Content notes are copied with the adventure and can be changed.
    clone = dm.post(f"/api/adventures/{spiders['id']}/clone").json()
    assert clone["content_notes"] == ["Undead", "spiders"]
    r = dm.patch(f"/api/adventures/{clone['id']}", json={"content_notes": []})
    assert r.json()["content_notes"] == []


def test_concerns(party):
    admin, dm, p1, p2 = party["admin"], party["dm"], party["p1"], party["p2"]
    cid = party["cid"]
    adv = create(party)
    r = p1.post(f"/api/campaigns/{cid}/safety-reports", json={"text": "A scene went too far.", "adventure_id": adv["id"]})
    assert r.status_code == 201 and r.json()["author_name"] is None
    p2.post(f"/api/campaigns/{cid}/safety-reports", json={"text": "Can we talk about pacing?", "anonymous": False})
    assert "safety.report" in notes(admin)

    all_ = admin.get(f"/api/campaigns/{cid}/safety-reports").json()
    assert len(all_) == 2 and {x["author_name"] for x in all_} == {None, "player2"}
    assert all_[1]["adventure_title"] == adv["title"]
    # Anonymous ones keep no author, so even their writer can't list them later; DMs see none.
    assert p1.get(f"/api/campaigns/{cid}/safety-reports").json() == []
    assert len(p2.get(f"/api/campaigns/{cid}/safety-reports").json()) == 1
    assert dm.get(f"/api/campaigns/{cid}/safety-reports").json() == []

    named = next(x for x in all_ if x["author_name"])
    assert dm.patch(f"/api/safety-reports/{named['id']}", json={"status": "resolved"}).status_code == 404
    r = admin.patch(f"/api/safety-reports/{named['id']}", json={"status": "resolved", "response": "Thanks, noted."})
    assert r.json()["status"] == "resolved" and r.json()["resolved_at"]
    assert "safety.resolved" in notes(p2)
    assert p2.get(f"/api/campaigns/{cid}/safety-reports").json()[0]["response"] == "Thanks, noted."
