"""Timeline wiki pages: dated in-world events, with links and DM-only events."""

import io
import zipfile


def W(world):
    return f"/api/campaigns/{world['cid']}/wiki"


def page(u, world, **kw):
    kw.setdefault("visibility", "players")
    r = u.post(W(world), json=kw)
    assert r.status_code == 201, r.text
    return r.json()


def test_timeline_events_links_and_secrets(world):
    dm, p1 = world["dm"], world["p1"]
    keep = page(dm, world, title="Old Keep")
    spider = page(dm, world, title="The Black Spider", visibility="dm")
    t = page(dm, world, title="History of the Vale", page_type="timeline", events=[
        {"date": "Spring 1203", "title": "The keep falls", "text": "Orcs take the [[Old Keep]]."},
        {"date": "Summer 1203", "title": "A spy arrives", "text": "[[The Black Spider]] hires goblins.",
         "dm_only": True},
        {"date": "  Autumn   1203 ", "title": "Founders return", "text": "See [[Nowhere Yet]]."},
    ])
    assert t["page_type"] == "timeline"
    assert [e["date"] for e in t["events"]] == ["Spring 1203", "Summer 1203", "Autumn 1203"]
    assert all(e["id"] for e in t["events"])
    assert f"[[page:{keep['id']}]]" in t["events"][0]["text"]
    assert t["events"][0]["edit_text"] == "Orcs take the [[Old Keep]]."
    assert "Nowhere Yet" in t["unresolved"]

    # Players never see the DM-only event, the page it links to, or a backlink from it.
    seen = p1.get(f"/api/wiki/{t['id']}").json()
    assert [e["title"] for e in seen["events"]] == ["The keep falls", "Founders return"]
    assert all(e["edit_text"] is None for e in seen["events"])
    assert "The Black Spider" not in {r["name"] for r in seen["refs"]}
    assert "Old Keep" in {r["name"] for r in seen["refs"]}
    assert t["id"] in {b["id"] for b in p1.get(f"/api/wiki/{keep['id']}").json()["backlinks"]}
    spider_back = dm.get(f"/api/wiki/{spider['id']}").json()["backlinks"]
    assert t["id"] in {b["id"] for b in spider_back}

    # Renames show through in the editor text; ids are kept across edits.
    dm.patch(f"/api/wiki/{keep['id']}", json={"title": "Ruined Keep"})
    t2 = dm.get(f"/api/wiki/{t['id']}").json()
    assert t2["events"][0]["edit_text"] == "Orcs take the [[Ruined Keep]]."
    first_id = t2["events"][0]["id"]
    events = [{**e, "text": e["edit_text"]} for e in t2["events"]]
    events.insert(0, {"date": "1200", "title": "Before it all"})
    r = dm.patch(f"/api/wiki/{t['id']}", json={"events": events})
    assert r.status_code == 200, r.text
    assert [e["title"] for e in r.json()["events"]][:2] == ["Before it all", "The keep falls"]
    assert r.json()["events"][1]["id"] == first_id

    # Players can't write events.
    assert p1.patch(f"/api/wiki/{t['id']}", json={"events": []}).status_code == 403


def test_history_restores_events(world):
    dm = world["dm"]
    t = page(dm, world, title="Chronology", page_type="timeline",
             events=[{"date": "Year 1", "title": "Founding"}])
    before = dm.get(f"/api/wiki/{t['id']}").json()
    dm.patch(f"/api/wiki/{t['id']}", json={"events": [
        *before["events"], {"date": "Year 2", "title": "Secret pact", "dm_only": True},
    ]})
    revs = dm.get(f"/api/wiki/{t['id']}/revisions").json()
    assert len(revs) == 2
    snap = dm.get(f"/api/wiki/{t['id']}/revisions/1").json()["snapshot"]
    assert [e["title"] for e in snap["events"]] == ["Founding"]
    r = dm.post(f"/api/wiki/{t['id']}/revisions/1/restore")
    assert [e["title"] for e in r.json()["events"]] == ["Founding"]


def test_validation(world):
    dm = world["dm"]
    r = dm.post(W(world), json={"title": "Bad", "page_type": "timeline", "events": [{"date": "x", "title": ""}]})
    assert r.status_code == 422


def test_vault_export_includes_events(world):
    dm, p1 = world["dm"], world["p1"]
    page(dm, world, title="Annals", page_type="timeline", events=[
        {"date": "1203", "title": "Open event", "text": "Everyone knows."},
        {"date": "1204", "title": "Hidden event", "text": "Shh.", "dm_only": True},
    ])

    def annals(u):
        z = zipfile.ZipFile(io.BytesIO(u.get(f"/api/campaigns/{world['cid']}/export/vault.zip").content))
        return z.read("Wiki/Annals.md").decode()

    assert "## 1203 · Open event" in annals(p1) and "Hidden event" not in annals(p1)
    assert "Hidden event (DM only)" in annals(dm)
