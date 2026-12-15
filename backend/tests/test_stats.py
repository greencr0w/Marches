"""Community statistics."""

from tests.test_adventures import create
from tests.test_ledger import completed


def stats(u, w):
    r = u.get(f"/api/campaigns/{w['cid']}/stats")
    assert r.status_code == 200, r.text
    return r.json()


def test_stats_count_sessions_people_and_rewards(party):
    dm, p1 = party["dm"], party["p1"]
    p1.patch(f"/api/characters/{party['p1c']}", json={"char_class": "Fighter 2 / Rogue 1"})
    party["p2"].patch(f"/api/characters/{party['p2c']}", json={"char_class": "Wizard 1"})
    a = completed(party)
    dm.post(f"/api/adventures/{a['id']}/rewards", json={"everyone": {"xp": 300, "gp": 25}})
    completed(party, players=("p1",))
    create(party)  # open, upcoming
    dm.post(f"/api/campaigns/{party['cid']}/wiki", json={"title": "Secret", "visibility": "dm"})
    dm.post(f"/api/campaigns/{party['cid']}/wiki", json={"title": "Town", "visibility": "players"})

    s = stats(p1, party)
    t = s["totals"]
    assert t["sessions"] == 2 and t["sessions_last_30_days"] == 2 and t["upcoming"] == 1
    assert t["players"] == 4 and t["dms"] == 2  # admin counts as a DM
    assert t["active_characters"] == 4 and t["wiki_pages"] == 1 and t["average_party"] == 1.5
    assert t["hexes_total"] is None  # DMs only
    assert sum(b["value"] for b in s["sessions_by_month"]) == 2 and len(s["sessions_by_month"]) == 12
    assert s["top_dms"] == [{"id": dm.user["id"], "label": dm.user["display_name"], "value": 2}]
    assert s["top_characters"][0] == {"id": party["p1c"], "label": "p1-hero", "value": 2}
    assert s["top_players"][0]["value"] == 2
    assert {b["label"]: b["value"] for b in s["classes"]} == {"Fighter": 1, "Rogue": 1, "Wizard": 1}
    assert {b["label"]: b["value"] for b in s["levels"]} == {"1": 2, "2": 2}
    assert {r["key"]: r["amount"] for r in s["rewards"]} == {"xp": 600, "gp": 50}
    assert stats(dm, party)["totals"]["hexes_total"] is not None


def test_empty_campaign_and_outsiders(world, make_user):
    s = stats(world["p1"], world)
    assert s["totals"]["sessions"] == 0 and s["first_session"] is None and s["totals"]["average_party"] is None
    assert make_user("outsider").get(f"/api/campaigns/{world['cid']}/stats").status_code == 404
