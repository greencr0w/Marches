from tests.test_adventures import create


def add_field(w, **kw):
    r = w["admin"].post(f"/api/campaigns/{w['cid']}/adventure-fields", json=kw)
    assert r.status_code == 201, r.text
    return r.json()


def titles(client, w, *filters):
    q = "&".join(f"attr={f}" for f in filters)
    r = client.get(f"/api/campaigns/{w['cid']}/adventures?{q}")
    assert r.status_code == 200, r.text
    return sorted(a["title"] for a in r.json())


def test_typed_fields_validate_and_filter(party):
    add_field(party, key="danger", label="Danger level", kind="number", min_value=1, max_value=5, required=True)
    add_field(party, key="region", label="Region", kind="select", options=["North", "Fens", "North"])
    add_field(party, key="night", label="Night session", kind="boolean")
    add_field(party, key="prep", label="Prep notes", kind="text", dm_only=True)

    # Only admins define fields
    r = party["dm"].post(f"/api/campaigns/{party['cid']}/adventure-fields", json={"key": "x", "label": "X"})
    assert r.status_code == 403

    url = f"/api/campaigns/{party['cid']}/adventures"
    base = {"title": "Bad", "publish": "now"}
    assert party["dm"].post(url, json=base).status_code == 422  # danger is required
    assert party["dm"].post(url, json={**base, "attributes": {"danger": 9}}).status_code == 422
    assert party["dm"].post(url, json={**base, "attributes": {"danger": 2, "region": "Moon"}}).status_code == 422
    assert party["dm"].post(url, json={**base, "attributes": {"danger": 2, "bogus": 1}}).status_code == 422

    a = create(party, title="Barrow", attributes={"danger": 2, "region": "North", "prep": "bring maps"})
    b = create(party, title="Mire", attributes={"danger": 4, "region": "Fens", "night": True})
    create(party, title="Hill", attributes={"danger": 3})
    assert a["attributes"] == {"danger": 2, "region": "North", "prep": "bring maps"}

    p1 = party["p1"]
    assert p1.get(f"/api/adventures/{a['id']}").json()["attributes"] == {"danger": 2, "region": "North"}
    assert [f["key"] for f in p1.get(f"/api/campaigns/{party['cid']}/adventure-fields").json()] == [
        "danger", "night", "region"]  # sorted by position then label; prep is DM-only

    assert titles(p1, party, "danger:<=3") == ["Barrow", "Hill"]
    assert titles(p1, party, "danger:>=3", "region:Fens") == ["Mire"]
    assert titles(p1, party, "danger:3") == ["Hill"]
    assert titles(p1, party, "night:true") == ["Mire"]
    assert titles(p1, party, "night:false") == ["Barrow", "Hill"]
    assert p1.get(f"/api/campaigns/{party['cid']}/adventures?attr=prep:x").status_code == 422  # DM-only
    assert titles(party["dm"], party, "prep:bring maps") == ["Barrow"]
    assert p1.get(f"/api/campaigns/{party['cid']}/adventures?attr=region:>=2").status_code == 422

    # Patch merges, and null clears one field
    r = party["dm"].patch(f"/api/adventures/{b['id']}", json={"attributes": {"night": None, "danger": 5}})
    assert r.json()["attributes"] == {"danger": 5, "region": "Fens"}

    # Clones keep the values
    c = party["dm"].post(f"/api/adventures/{a['id']}/clone").json()
    assert c["attributes"]["danger"] == 2


def test_field_definition_rules(party):
    url = f"/api/campaigns/{party['cid']}/adventure-fields"
    adm = party["admin"]
    assert adm.post(url, json={"key": "r", "label": "R", "kind": "select"}).status_code == 422  # no options
    assert adm.post(url, json={"key": "t", "label": "T", "kind": "text", "min_value": 1}).status_code == 422
    assert adm.post(url, json={"key": "n", "label": "N", "kind": "number", "min_value": 5, "max_value": 1}).status_code == 422
    d = add_field(party, key="tier", label="Tier", kind="number", min_value=1, max_value=4)
    assert adm.post(url, json={"key": "tier", "label": "Again"}).status_code == 409
    r = adm.patch(f"/api/adventure-fields/{d['id']}", json={"label": "Tier of play", "filterable": False})
    assert r.json()["label"] == "Tier of play" and r.json()["filterable"] is False
    a = create(party, attributes={"tier": 2})
    assert adm.delete(f"/api/adventure-fields/{d['id']}").status_code == 204
    assert party["dm"].get(f"/api/adventures/{a['id']}").json()["attributes"] == {}
