"""Pages and map markers known only to the characters who found them."""

from tests.test_adventures import notes
from tests.test_maps import put
from tests.test_wiki import W, page, titles


def test_known_page_reaches_only_its_characters(party):
    w = party
    p = page(w["dm"], w, title="The Sunken Vault", visibility="known", known_by=[w["p1c"]], body="Below the mill.")
    assert p["known_by"] == [w["p1c"]] and p["known_by_names"] == ["p1-hero"]
    assert "knowledge.learned" in notes(w["p1"])
    assert titles(w["p1"], w) == {"The Sunken Vault"}
    assert titles(w["p2"], w) == set()
    assert w["p2"].get(f"/api/wiki/{p['id']}").status_code == 404
    assert w["p1"].get(f"/api/wiki/{p['id']}").json()["known_by_names"] == ["p1-hero"]
    # Telling another character: p2 learns of it; p1 isn't told again.
    before = len(w["p1"].get("/api/notifications").json())
    r = w["dm"].patch(f"/api/wiki/{p['id']}", json={"known_by": [w["p1c"], w["p2c"]]})
    assert r.status_code == 200, r.text
    assert titles(w["p2"], w) == {"The Sunken Vault"}
    assert "knowledge.learned" in notes(w["p2"])
    assert len(w["p1"].get("/api/notifications").json()) == before
    # A page linking to it shows the link to those who know, plain text to others.
    page(w["dm"], w, title="Mill", body="Something is under [[The Sunken Vault]].")
    mill = next(x for x in w["p3"].get(W(w)).json() if x["title"] == "Mill")
    assert w["p3"].get(f"/api/wiki/{mill['id']}").json()["refs"] == []
    assert len(w["p1"].get(f"/api/wiki/{mill['id']}").json()["refs"]) == 1
    # Back to DMs only.
    w["dm"].patch(f"/api/wiki/{p['id']}", json={"visibility": "dm"})
    assert titles(w["p1"], w) == {"Mill"}


def test_known_marker_shows_on_the_map_even_on_fog(party):
    w = party
    put(w["dm"], w, 3, 3, "forest")  # placed, but fogged for players
    r = w["dm"].post(f"/api/maps/{w['map']}/markers",
                     json={"q": 3, "r": 3, "label": "Witch's hut", "visibility": "known", "known_by": [w["p2c"]]})
    assert r.status_code == 201, r.text
    mk = r.json()
    assert mk["known_by_names"] == ["p2-hero"]
    assert "knowledge.learned" in notes(w["p2"])

    def labels(u):
        return [x["label"] for x in u.get(f"/api/maps/{w['map']}").json()["markers"]]

    assert labels(w["p2"]) == ["Witch's hut"]
    assert labels(w["p1"]) == []
    assert w["p2"].get(f"/api/maps/{w['map']}").json()["cells"] == []  # the hex itself stays fogged
    assert labels(w["dm"]) == ["Witch's hut"]
    # Cells can't be "known"; only markers.
    assert put(w["dm"], w, 4, 4, visibility="known").status_code == 422
    # Switching an unknown marker to known tells the characters already listed.
    r = w["dm"].post(f"/api/maps/{w['map']}/markers", json={"q": 3, "r": 3, "label": "Cairn", "known_by": [w["p1c"]]})
    assert labels(w["p1"]) == []
    assert "knowledge.learned" not in notes(w["p1"])
    w["dm"].patch(f"/api/markers/{r.json()['id']}", json={"visibility": "known"})
    assert labels(w["p1"]) == ["Cairn"]
    assert "knowledge.learned" in notes(w["p1"])
