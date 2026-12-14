from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from tests.test_adventures import create
from tests.test_ledger import completed


def C(w):
    return f"/api/campaigns/{w['cid']}/catchup"


def J(w):
    return f"/api/campaigns/{w['cid']}/journal"


def iso(dt):
    return dt.isoformat()


def ago(**kw):
    return datetime.now(UTC) - timedelta(**kw)


def digest(u, w, **params):
    r = u.get(C(w), params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_digest_only_shows_what_the_reader_may_see(party):
    dm, p1, p2 = party["dm"], party["p1"], party["p2"]
    m, forest = party["map"], party["tiles"]["forest"]
    since = iso(ago(minutes=5))

    dm.post(J(party), json={"kind": "official", "title": "The bridge fell"})
    dm.post(J(party), json={"kind": "dm_private", "title": "Secret plan"})
    p2.post(J(party), json={"title": "Unreviewed rumour"})  # submitted, not approved
    approved = p2.post(J(party), json={"title": "We saw a dragon"}).json()
    dm.post(f"/api/journal/{approved['id']}/review", json={"decision": "approve"})
    dm.put(f"/api/maps/{m}/cells/1/1", json={"tile_id": forest, "visibility": "revealed", "label": "Old Mill"})
    dm.put(f"/api/maps/{m}/cells/2/2", json={"tile_id": forest})  # fogged
    dm.post(f"/api/campaigns/{party['cid']}/wiki", json={"title": "Bridge", "visibility": "players"})
    dm.post(f"/api/campaigns/{party['cid']}/wiki", json={"title": "Plot twist", "visibility": "dm"})
    create(party, title="To the mill")
    create(party, title="Not yet", publish="draft")

    d = digest(p1, party, since=since)
    assert {c["title"] for c in d["chronicle"]} == {"The bridge fell", "We saw a dragon"}
    assert [h["label"] for h in d["hexes"]] == ["Old Mill"] and d["hexes_total"] == 1
    assert [p["title"] for p in d["wiki"]] == ["Bridge"]
    assert [a["title"] for a in d["adventures"]] == ["To the mill"]
    assert not d["empty"]

    # Your own notes aren't news to you.
    assert "We saw a dragon" not in {c["title"] for c in digest(p2, party, since=since)["chronicle"]}
    # DMs see DM-only wiki pages edited by other DMs, never their own edits.
    assert digest(dm, party, since=since)["wiki"] == []
    assert {p["title"] for p in digest(party["admin"], party, since=since)["wiki"]} == {"Bridge", "Plot twist"}


def test_mark_seen_moves_the_default_window(party):
    dm, p1 = party["dm"], party["p1"]
    dm.post(J(party), json={"kind": "official", "title": "Old news"})
    assert [c["title"] for c in digest(p1, party)["chronicle"]] == ["Old news"]  # default: last 14 days
    until = digest(p1, party)["until"]
    assert p1.post(f"{C(party)}/seen", json={"at": until}).status_code == 204
    assert digest(p1, party)["empty"] is True
    dm.post(J(party), json={"kind": "official", "title": "Fresh news"})
    assert [c["title"] for c in digest(p1, party)["chronicle"]] == ["Fresh news"]
    # Marking an earlier time never moves the mark backwards.
    p1.post(f"{C(party)}/seen", json={"at": iso(ago(days=3))})
    assert [c["title"] for c in digest(p1, party)["chronicle"]] == ["Fresh news"]
    # Marks are per person.
    assert len(digest(party["p2"], party)["chronicle"]) == 2


def test_wiki_news_ignores_hidden_changes(party):
    dm, p1 = party["dm"], party["p1"]
    page = dm.post(f"/api/campaigns/{party['cid']}/wiki", json={"title": "Mayor", "visibility": "players"}).json()
    p1.post(f"{C(party)}/seen", json={})
    dm.patch(f"/api/wiki/{page['id']}", json={"dm_notes": "secretly a vampire"})
    assert digest(p1, party)["wiki"] == []
    dm.patch(f"/api/wiki/{page['id']}", json={"summary": "Runs the town"})
    assert [p["title"] for p in digest(p1, party)["wiki"]] == ["Mayor"]


def test_rewards_are_private(party):
    dm, p1, p2 = party["dm"], party["p1"], party["p2"]
    since = iso(ago(minutes=5))
    a = completed(party)
    dm.post(f"/api/adventures/{a['id']}/rewards", json={"everyone": {"xp": 100, "gp": 5}})
    mine = digest(p1, party, since=since)["rewards"]
    assert {r["character_name"] for r in mine} == {"p1-hero"}
    assert sorted(r["amount"] for r in mine) == [5, 100]

    s = p1.get(f"/api/adventures/{a['id']}/summary").json()
    assert {p["name"] for p in s["party"]} == {"p1-hero", "p2-hero"}
    assert {r["character_name"] for r in s["rewards"]} == {"p1-hero"}
    assert {r["character_name"] for r in dm.get(f"/api/adventures/{a['id']}/summary").json()["rewards"]} == {
        "p1-hero", "p2-hero"}
    assert [x["title"] for x in digest(p2, party, since=since)["sessions"]] == [a["title"]]


def test_character_catchup_starts_at_last_session(party, engine):
    dm, p1 = party["dm"], party["p1"]
    a = completed(party, players=("p1",))
    with engine.begin() as c:
        c.execute(text("update adventures set completed_at = now() - interval '10 days' where id=:i"), {"i": a["id"]})
        c.execute(text("update journal_entries set created_at = now() - interval '20 days'"))
    dm.post(J(party), json={"kind": "official", "title": "While you were away"})
    d = p1.get(f"/api/characters/{party['p1c']}/catchup").json()
    assert d["scope"] == "character" and d["scope_label"] == "p1-hero"
    assert datetime.fromisoformat(d["since"]) < ago(days=9)
    assert [c["title"] for c in d["chronicle"]] == ["While you were away"]
    # Only the owner and DMs.
    assert party["p2"].get(f"/api/characters/{party['p1c']}/catchup").status_code == 404
    assert dm.get(f"/api/characters/{party['p1c']}/catchup").status_code == 200


def test_region_digest(party):
    dm, p1 = party["dm"], party["p1"]
    m, forest = party["map"], party["tiles"]["forest"]
    since = iso(ago(minutes=5))
    centre = dm.put(f"/api/maps/{m}/cells/5/5", json={"tile_id": forest, "visibility": "revealed", "label": "Ford"}).json()
    near = dm.put(f"/api/maps/{m}/cells/6/5", json={"tile_id": forest, "visibility": "revealed"}).json()
    far = dm.put(f"/api/maps/{m}/cells/20/20", json={"tile_id": forest, "visibility": "revealed"}).json()
    fog = dm.put(f"/api/maps/{m}/cells/9/9", json={"tile_id": forest}).json()
    dm.post(J(party), json={"kind": "official", "title": "At the ford", "hex_ids": [near["id"]]})
    dm.post(J(party), json={"kind": "official", "title": "Far away", "hex_ids": [far["id"]]})
    d = digest(p1, party, since=since, hex_id=centre["id"], radius=2)
    assert d["scope"] == "region" and "Ford" in d["scope_label"]
    assert [c["title"] for c in d["chronicle"]] == ["At the ford"]
    assert {h["id"] for h in d["hexes"]} == {centre["id"], near["id"]}
    # A fogged hex can't be used to probe a region.
    assert p1.get(C(party), params={"hex_id": fog["id"]}).status_code == 404
    assert dm.get(C(party), params={"hex_id": fog["id"]}).status_code == 200


def test_session_summary_and_journal_links(party, engine):
    dm, p1, p3 = party["dm"], party["p1"], party["p3"]
    a = completed(party)
    recap = dm.post(J(party), json={"kind": "official", "title": "Recap", "adventure_id": a["id"]}).json()
    assert recap["adventure_id"] == a["id"] and recap["adventure_title"] == a["title"]
    note = p1.post(J(party), json={"title": "My view", "adventure_id": a["id"]}).json()
    # Pending notes don't appear in the summary until approved.
    assert [r["title"] for r in p3.get(f"/api/adventures/{a['id']}/summary").json()["recaps"]] == ["Recap"]
    dm.post(f"/api/journal/{note['id']}/review", json={"decision": "approve"})
    s = p3.get(f"/api/adventures/{a['id']}/summary").json()
    assert [r["title"] for r in s["recaps"]] == ["Recap", "My view"]
    assert {e["title"] for e in p3.get(J(party), params={"adventure_id": a["id"]}).json()} == {"Recap", "My view"}

    # Hexes revealed while the session ran.
    with engine.begin() as c:
        c.execute(text("update adventures set starts_at = now() - interval '3 hours' where id=:i"), {"i": a["id"]})
    m, forest = party["map"], party["tiles"]["forest"]
    dm.put(f"/api/maps/{m}/cells/3/3", json={"tile_id": forest, "visibility": "revealed", "label": "Cave"})
    assert [h["label"] for h in p3.get(f"/api/adventures/{a['id']}/summary").json()["hexes_revealed"]] == ["Cave"]

    # Drafts can't be linked or summarised by players.
    draft = create(party, title="Secret", publish="draft")
    assert p1.post(J(party), json={"title": "x", "adventure_id": draft["id"]}).status_code == 422
    assert p1.get(f"/api/adventures/{draft['id']}/summary").status_code == 404
    # Unlinking.
    r = dm.patch(f"/api/journal/{recap['id']}", json={"adventure_id": None})
    assert r.json()["adventure_id"] is None


def test_timeline(party, engine):
    dm, p1 = party["dm"], party["p1"]
    a = completed(party)
    dm.post(J(party), json={"kind": "official", "title": "Ancient history", "session_date": "2026-01-05"})
    dm.post(J(party), json={"kind": "dm_private", "title": "Hidden", "session_date": "2026-01-05"})
    t = p1.get(f"/api/campaigns/{party['cid']}/timeline").json()
    days = {d["day"]: d for d in t["days"]}
    assert [c["title"] for c in days["2026-01-05"]["chronicle"]] == ["Ancient history"]
    assert any(s["id"] == a["id"] for d in t["days"] for s in d["sessions"])
    older = p1.get(f"/api/campaigns/{party['cid']}/timeline", params={"before": "2026-01-05"}).json()
    assert older["days"] == []
    page = p1.get(f"/api/campaigns/{party['cid']}/timeline", params={"days": 1}).json()
    assert len(page["days"]) == 1 and page["next_before"] is not None


def test_hub_gated_adventures_stay_hidden(party):
    from tests.test_hubs import discover, hub

    since = iso(ago(minutes=5))
    h = hub(party)
    a = create(party, title="Trouble at Brindlemark", hub_id=h["id"])
    assert digest(party["p1"], party, since=since)["adventures"] == []
    assert party["p1"].get(f"/api/adventures/{a['id']}/summary").status_code == 404
    assert party["p1"].post(J(party), json={"title": "x", "adventure_id": a["id"]}).status_code == 422
    assert [x["title"] for x in digest(party["admin"], party, since=since)["adventures"]] == ["Trouble at Brindlemark"]
    discover(party, h["id"])
    assert [x["title"] for x in digest(party["p1"], party, since=since)["adventures"]] == ["Trouble at Brindlemark"]
