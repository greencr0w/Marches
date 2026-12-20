"""Wiki page templates: built-in ones, the campaign's own, DMs only."""


def test_templates(world):
    url = f"/api/campaigns/{world['cid']}/wiki-templates"
    builtin = world["dm"].get(url).json()
    assert {t["page_type"] for t in builtin} >= {"npc", "place", "faction", "item"}
    npc = next(t for t in builtin if t["id"] == "builtin-npc")
    assert npc["builtin"] and "Ancestry" in npc["attributes"] and "## Secrets" in npc["dm_notes"]
    assert world["p1"].get(url).status_code == 403
    assert world["p1"].post(url, json={"name": "x"}).status_code == 403

    r = world["dm"].post(url, json={"name": "Tavern", "page_type": "place", "attributes": {"Owner": "", "Ale": "Brown"},
                                    "body": "## On tap\n\n- [[House ale]]\n"})
    assert r.status_code == 201, r.text
    t = r.json()
    assert world["dm"].get(url).json()[0]["name"] == "Tavern"  # own templates first
    assert world["dm"].post(url, json={"name": "x", "page_type": "nope"}).status_code == 422
    r = world["dm"].put(f"/api/wiki-templates/{t['id']}", json={**t, "name": "Inn"})
    assert r.json()["name"] == "Inn" and r.json()["attributes"] == {"Owner": "", "Ale": "Brown"}
    assert world["dm"].delete(f"/api/wiki-templates/{t['id']}").status_code == 204
    assert all(x["builtin"] for x in world["dm"].get(url).json())
