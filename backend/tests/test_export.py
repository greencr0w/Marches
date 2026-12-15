import csv
import io
import zipfile


def vault(u, w):
    r = u.get(f"/api/campaigns/{w['cid']}/export/vault.zip")
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    return {n: z.read(n).decode() for n in z.namelist()}


def page(u, w, **kw):
    kw.setdefault("visibility", "players")
    r = u.post(f"/api/campaigns/{w['cid']}/wiki", json=kw)
    assert r.status_code == 201, r.text
    return r.json()


def test_vault_follows_visibility_and_converts_links(party):
    dm, p1 = party["dm"], party["p1"]
    folder = page(dm, party, title="Places", page_type="folder")
    page(dm, party, title="Cult HQ", visibility="dm")
    page(dm, party, title="Oak/hurst?", parent_id=folder["id"], category="Towns", attributes={"Ruler": 'Mayor "B"'},
         body="Near [[Cult HQ|a ruin]]. Home of [[@p1-hero]]. See [[Places]].", dm_notes="Bribes [[Cult HQ]].")
    dm.post(f"/api/campaigns/{party['cid']}/journal", json={"kind": "official", "title": "Session 1",
                                                          "session_date": "2026-03-01", "body": "We met."})
    dm.post(f"/api/campaigns/{party['cid']}/journal", json={"kind": "dm_private", "title": "Plans"})

    mine = vault(p1, party)
    assert "Wiki/Places/Oak-hurst-.md" in mine
    assert not any("Cult HQ" in n for n in mine) and not any(n.startswith("DM only/") for n in mine)
    text = mine["Wiki/Places/Oak-hurst-.md"]
    assert "Near a ruin." in text and "Home of p1-hero." in text and "[[Places]]" in text
    assert "DM notes" not in text and "Bribes" not in text
    assert 'Ruler": "Mayor \\"B\\""' in text and "visibility: players" in text
    assert "Chronicle/2026-03-01 Session 1.md" in mine

    dms = vault(dm, party)
    assert "Wiki/Cult HQ.md" in dms and any(n.startswith("DM only/") for n in dms)
    assert "[[Cult HQ|a ruin]]" in dms["Wiki/Places/Oak-hurst-.md"]
    assert "> Bribes [[Cult HQ]]." in dms["Wiki/Places/Oak-hurst-.md"]


def test_characters_csv(party, make_user):
    dm, p1 = party["dm"], party["p1"]
    p1.patch(f"/api/characters/{party['p1c']}", json={"background": "=HYPERLINK(\"x\")"})
    r = p1.get(f"/api/campaigns/{party['cid']}/export/characters.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text.lstrip("﻿"))))
    assert {x["name"] for x in rows} == {"p1-hero", "p2-hero", "p3-hero", "p4-hero"}
    me = next(x for x in rows if x["name"] == "p1-hero")
    other = next(x for x in rows if x["name"] == "p2-hero")
    assert me["background"].startswith("'=")  # no spreadsheet formulas
    assert me.get("gp") == "0" and other.get("gp") == ""  # balances only for your own characters
    dm_rows = list(csv.DictReader(io.StringIO(dm.get(f"/api/campaigns/{party['cid']}/export/characters.csv").text.lstrip("﻿"))))
    assert all(x["gp"] == "0" for x in dm_rows)
    assert make_user("stranger").get(f"/api/campaigns/{party['cid']}/export/characters.csv").status_code == 404
