"""Ability score and hit point rolls made in Marches."""

from tests.test_discord import linked  # noqa: F401
from tests.test_progression import grant

ROLLS = "999999999999999999"


def rolls(u, char_id):
    r = u.get(f"/api/characters/{char_id}/rolls")
    assert r.status_code == 200, r.text
    return r.json()


def test_stat_roll_once_and_dm_void(party):
    p1, p2, dm = party["p1"], party["p2"], party["dm"]
    cid = party["p1c"]
    info = rolls(p1, cid)
    assert info["stat_formula"] == "4d6kh3" and info["can_roll"] and not info["can_void"]
    assert p2.post(f"/api/characters/{cid}/rolls/stats").status_code == 403

    r = p1.post(f"/api/characters/{cid}/rolls/stats")
    assert r.status_code == 201, r.text
    roll = r.json()
    assert roll["kind"] == "stats" and len(roll["detail"]["sets"]) == 6
    for s in roll["detail"]["sets"]:
        assert len(s["dice"]) == 4 and len(s["kept"]) == 3 and s["total"] == sum(s["kept"])
    assert roll["total"] == sum(s["total"] for s in roll["detail"]["sets"])
    assert p1.post(f"/api/characters/{cid}/rolls/stats").status_code == 409

    # Everyone can see the roll; a DM can void it, and then the player may roll again.
    assert [x["id"] for x in rolls(p2, cid)["rolls"]] == [roll["id"]]
    assert p1.post(f"/api/rolls/{roll['id']}/void", json={}).status_code == 403
    v = dm.post(f"/api/rolls/{roll['id']}/void", json={"reason": "Rolled before approval"})
    assert v.status_code == 200 and v.json()["voided_at"] and v.json()["void_reason"] == "Rolled before approval"
    assert p1.post(f"/api/characters/{cid}/rolls/stats").status_code == 201
    assert len(rolls(p1, cid)["rolls"]) == 2


def test_hidden_abilities_hide_stat_rolls_from_other_players(party):
    p1, p2, dm = party["p1"], party["p2"], party["dm"]
    cid = party["p1c"]
    p1.post(f"/api/characters/{cid}/rolls/stats")
    p1.patch(f"/api/characters/{cid}", json={"hidden_sections": ["abilities"]})
    assert rolls(p2, cid)["rolls"] == []
    assert len(rolls(dm, cid)["rolls"]) == 1 and len(rolls(p1, cid)["rolls"]) == 1


def test_campaign_formula_setting(party):
    admin, p1 = party["admin"], party["p1"]
    url = f"/api/campaigns/{party['cid']}"
    assert admin.patch(url, json={"stat_roll_formula": "4d6x"}).status_code == 422
    assert admin.patch(url, json={"stat_roll_formula": "3D6"}).json()["stat_roll_formula"] == "3d6"
    r = p1.post(f"/api/characters/{party['p1c']}/rolls/stats").json()
    assert r["formula"] == "3d6" and all(len(s["kept"]) == 3 for s in r["detail"]["sets"])
    admin.patch(url, json={"stat_roll_formula": ""})
    assert party["p2"].post(f"/api/characters/{party['p2c']}/rolls/stats").status_code == 409


def test_hp_rolls_per_level(party):
    p1 = party["p1"]
    cid = party["p1c"]
    p1.patch(f"/api/characters/{cid}", json={"char_class": "Fighter 3 / Wizard 1"})
    info = rolls(p1, cid)
    assert info["classes"] == [{"name": "Fighter", "die": 10}, {"name": "Wizard", "die": 6}]
    assert info["level"] == 1
    url = f"/api/characters/{cid}/rolls/hp"
    assert p1.post(url, json={"level": 2, "class_name": "Fighter"}).status_code == 409  # still level 1

    grant(party, cid, "xp", 900)  # level 3
    assert p1.post(url, json={"level": 2}).status_code == 422  # two classes: say which
    assert p1.post(url, json={"level": 2, "class_name": "Bard"}).status_code == 422
    r = p1.post(url, json={"level": 2, "class_name": "fighter", "bonus": 2})
    assert r.status_code == 201, r.text
    hp = r.json()
    assert hp["level"] == 2 and hp["detail"]["die"] == 10 and 1 <= hp["detail"]["roll"] <= 10
    assert hp["total"] == hp["detail"]["roll"] + 2 and hp["formula"] == "1d10+2"
    assert p1.post(url, json={"level": 2, "class_name": "Fighter"}).status_code == 409
    low = p1.post(url, json={"level": 3, "class_name": "Wizard", "bonus": -5}).json()
    assert low["total"] == max(1, low["detail"]["roll"] - 5)
    assert p1.post(url, json={"level": 4, "class_name": "Fighter"}).status_code == 409

    party["admin"].patch(f"/api/campaigns/{party['cid']}", json={"hp_rolls": False})
    assert rolls(p1, cid)["hp_rolls"] is False


def test_unknown_class_needs_a_die(party):
    p1 = party["p1"]
    cid = party["p1c"]
    p1.patch(f"/api/characters/{cid}", json={"char_class": "Blood Hunter 2"})
    grant(party, cid, "xp", 300)
    url = f"/api/characters/{cid}/rolls/hp"
    assert p1.post(url, json={"level": 2}).status_code == 422
    assert p1.post(url, json={"level": 2, "die": 10}).json()["detail"]["die"] == 10


def test_rolls_are_posted_to_discord(linked):  # noqa: F811
    bot = linked["bot"]
    bot.ack(items=[{"id": i["id"], "ok": True} for i in bot.outbox()["items"]])
    p1 = linked["p1"]
    # Without a rolls channel or a forum thread there is nowhere to post.
    p1.post(f"/api/characters/{linked['p1c']}/rolls/stats")
    assert [i for i in bot.outbox()["items"] if i["action"] == "post"] == []

    s = linked["admin"].get(f"/api/campaigns/{linked['cid']}/discord").json()
    s["rolls_channel_id"] = ROLLS
    assert linked["admin"].put(f"/api/campaigns/{linked['cid']}/discord", json=s).status_code == 200
    bot.ack(items=[{"id": i["id"], "ok": True} for i in bot.outbox()["items"]])
    r = linked["p2"].post(f"/api/characters/{linked['p2c']}/rolls/stats").json()
    posts = [i for i in bot.outbox()["items"] if i["action"] == "post"]
    assert len(posts) == 1 and posts[0]["channel_id"] == ROLLS
    assert "p2-hero" in posts[0]["content"] and f"total {r['total']}" in posts[0]["content"]
