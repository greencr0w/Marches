"""Handouts: hidden until released, then only for the party, chosen characters or everyone."""

from tests.test_adventures import create, notes, signup
from tests.test_media_rulesets import png


def handout(w, **kw):
    r = w["dm"].post(f"/api/campaigns/{w['cid']}/handouts", json={"title": "A letter sealed in black wax", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def titles(u, w, **params):
    r = u.get(f"/api/campaigns/{w['cid']}/handouts", params=params)
    assert r.status_code == 200, r.text
    return [h["title"] for h in r.json()]


def test_party_handout_released_to_confirmed_players_only(party):
    w = party
    adv = create(w, max_players=2)
    for p in ("p1", "p2", "p3"):
        assert signup(w, p, adv["id"]).status_code in (200, 201)
    img = w["dm"].post(f"/api/campaigns/{w['cid']}/media/handouts", files={"file": ("h.png", png(), "image/png")})
    assert img.status_code == 201, img.text
    assert w["p1"].post(f"/api/campaigns/{w['cid']}/media/handouts", files={"file": ("h.png", png(), "image/png")}).status_code == 403
    h = handout(w, adventure_id=adv["id"], body="Meet me at the mill.", image_id=img.json()["id"])
    assert h["released_at"] is None and h["character_ids"] == []
    assert titles(w["p1"], w) == []
    assert w["p1"].get(f"/api/media/{img.json()['id']}").status_code == 404
    assert w["p1"].post(f"/api/handouts/{h['id']}/release").status_code == 403

    r = w["dm"].post(f"/api/handouts/{h['id']}/release")
    assert r.status_code == 200, r.text
    assert sorted(r.json()["character_names"]) == ["p1-hero", "p2-hero"]  # p3 is waitlisted
    assert w["dm"].post(f"/api/handouts/{h['id']}/release").status_code == 409
    assert titles(w["p1"], w, adventure_id=adv["id"]) == ["A letter sealed in black wax"]
    assert titles(w["p1"], w, character_id=w["p1c"]) == ["A letter sealed in black wax"]
    assert titles(w["p3"], w) == []
    assert "handout.released" in notes(w["p2"]) and "handout.released" not in notes(w["p3"])
    assert w["p1"].get(f"/api/media/{img.json()['id']}").status_code == 200
    assert w["p3"].get(f"/api/media/{img.json()['id']}").status_code == 404


def test_chosen_characters_everyone_and_checks(party):
    w = party
    assert w["dm"].post(f"/api/campaigns/{w['cid']}/handouts", json={"title": "x"}).status_code == 422  # party needs an adventure
    assert w["dm"].post(f"/api/campaigns/{w['cid']}/handouts", json={"title": "x", "audience": "characters"}).status_code == 422
    adv = create(w)
    assert w["dm"].post(f"/api/campaigns/{w['cid']}/handouts",
                        json={"title": "x", "adventure_id": adv["id"], "release": True}).status_code == 409  # no party yet
    handout(w, title="Wanted poster", audience="everyone", release=True)
    handout(w, title="A private note", audience="characters", character_ids=[w["p2c"]], release=True)
    assert titles(w["p1"], w) == ["Wanted poster"]
    assert titles(w["p2"], w) == ["A private note", "Wanted poster"]
    draft = handout(w, title="Draft", audience="characters", character_ids=[w["p1c"]])
    r = w["dm"].put(f"/api/handouts/{draft['id']}", json={"title": "Final", "audience": "characters",
                                                          "character_ids": [w["p1c"], w["p3c"]], "release": True})
    assert r.status_code == 200 and r.json()["released_at"]
    assert titles(w["p3"], w) == ["Final", "Wanted poster"]
    assert w["dm"].delete(f"/api/handouts/{draft['id']}").status_code == 204
    assert titles(w["p3"], w) == ["Wanted poster"]
