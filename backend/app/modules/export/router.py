"""Exports: the wiki and chronicle as an Obsidian-ready Markdown vault, and characters as CSV.

Exports go through the same visibility rules as the API: a player's export holds only what that
player can already read, and DM notes appear only in a DM's export."""

import csv
import io
import re
import uuid
import zipfile
from datetime import date

from fastapi import APIRouter
from fastapi.responses import Response
from sqlalchemy import select

from app.core.audit import audit
from app.core.deps import DB, CurrentUser, get_membership
from app.modules.characters.router import list_characters
from app.modules.journals.models import EntryKind, EntryStatus, JournalEntry
from app.modules.journals.router import _visible_filter as journal_visible
from app.modules.users.models import User
from app.modules.wiki import links as wl
from app.modules.wiki.models import WikiPage
from app.modules.wiki.router import (
    _event_texts,
    _hex_ids,
    _visible_characters,
    _visible_hexes,
    visible_filter,
)

router = APIRouter(tags=["export"])

_BAD = re.compile(r'[\\/:*?"<>|#^\[\]\x00-\x1f]')


def safe_name(title: str, taken: set[str]) -> str:
    """A file name Obsidian (and Windows, macOS, Linux) accepts, unique within its folder."""
    base = _BAD.sub("-", title).strip(" .") or "Untitled"
    base = base[:120]
    name, n = base, 2
    while name.lower() in taken:
        name, n = f"{base} ({n})", n + 1
    taken.add(name.lower())
    return name


def _yaml(v: str) -> str:
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def obsidian_text(body: str, page_names: dict[uuid.UUID, str], char_names: dict[uuid.UUID, str]) -> str:
    """Stored [[page:<id>]] tokens become Obsidian [[File name]] links; character links become
    plain names; links the reader can't see keep only their shown text."""

    def sub(m: re.Match) -> str:
        parsed = wl.parse_id(m.group(1))
        label = m.group(2).strip() if m.group(2) and m.group(2).strip() else None
        if parsed is None:
            return m.group(0)  # a wanted page: Obsidian shows it as an unresolved link too
        kind, i = parsed
        if kind == "page" and i in page_names:
            return f"[[{page_names[i]}|{label}]]" if label else f"[[{page_names[i]}]]"
        if kind == "character" and i in char_names:
            return label or char_names[i]
        return label or "…"

    return wl.TOKEN.sub(sub, body)


@router.get("/campaigns/{campaign_id}/export/vault.zip")
def export_vault(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    m = get_membership(db, campaign_id, user)
    pages = list(db.scalars(
        select(WikiPage).where(WikiPage.campaign_id == campaign_id, visible_filter(m)).order_by(WikiPage.title)
    ))
    by_id = {p.id: p for p in pages}

    # Folder paths follow the page tree (only through parents the reader can see).
    def folder(p: WikiPage) -> list[str]:
        out, cur, seen = [], p.parent_id, set()
        while cur in by_id and cur not in seen:
            seen.add(cur)
            out.append(by_id[cur].title)
            cur = by_id[cur].parent_id
        return list(reversed(out))

    taken: dict[str, set[str]] = {}
    paths: dict[uuid.UUID, str] = {}
    file_names: dict[uuid.UUID, str] = {}
    for p in pages:
        parts = ["Wiki", *[safe_name(x, set()) for x in folder(p)]]
        d = "/".join(parts)
        file_names[p.id] = safe_name(p.title, taken.setdefault(d.lower(), set()))
        paths[p.id] = f"{d}/{file_names[p.id]}.md"
    # Obsidian resolves [[name]] by file name anywhere in the vault; use the path when names repeat.
    counts: dict[str, int] = {}
    for n in file_names.values():
        counts[n.lower()] = counts.get(n.lower(), 0) + 1
    link_names = {i: (n if counts[n.lower()] == 1 else paths[i][:-3]) for i, n in file_names.items()}

    char_ids = set()
    for p in pages:
        char_ids |= {i for t, i in wl.stored_ids(p.body) if t == "character"}
        char_ids |= {i for t, i in wl.stored_ids(_event_texts(p, m.is_dm)) if t == "character"}
        if m.is_dm:
            char_ids |= {i for t, i in wl.stored_ids(p.dm_notes) if t == "character"}
    chars = _visible_characters(db, m, char_ids)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in pages:
            fm = ["---", f"type: {p.page_type}", f"visibility: {p.visibility}"]
            if p.category:
                fm.append(f"category: {_yaml(p.category)}")
            if p.summary:
                fm.append(f"summary: {_yaml(p.summary)}")
            for k, v in (p.attributes or {}).items():
                fm.append(f"{_yaml(k)}: {_yaml(v)}")
            hexes = _visible_hexes(db, m, set(_hex_ids(db, p)))
            if hexes:
                fm.append("hexes: [" + ", ".join(_yaml(h) for h in sorted(hexes.values())) + "]")
            fm += [f"updated: {p.updated_at.date().isoformat()}", "---", ""]
            text = "\n".join(fm) + f"# {p.title}\n\n" + obsidian_text(p.body, link_names, chars).strip() + "\n"
            for e in p.events or []:
                if e.get("dm_only") and not m.is_dm:
                    continue
                head = " · ".join(x for x in (e.get("date", ""), e.get("title", "")) if x)
                text += f"\n## {head}{' (DM only)' if e.get('dm_only') else ''}\n\n"
                text += obsidian_text(e.get("text", ""), link_names, chars).strip() + "\n"
            if m.is_dm and p.dm_notes.strip():
                notes = obsidian_text(p.dm_notes, link_names, chars).strip()
                text += "\n> [!warning] DM notes (hidden from players)\n" + "".join(
                    f"> {line}\n" for line in notes.splitlines()
                )
            z.writestr(paths[p.id], text)

        entries = list(db.scalars(
            select(JournalEntry).where(
                JournalEntry.campaign_id == campaign_id, journal_visible(m),
                JournalEntry.status == EntryStatus.approved.value,
            ).order_by(JournalEntry.session_date.nulls_last(), JournalEntry.created_at)
        ))
        authors = {
            u.id: u.display_name
            for u in db.scalars(select(User).where(User.id.in_({e.author_id for e in entries if e.author_id})))
        } if entries else {}
        jtaken: set[str] = set()
        for e in entries:
            day = (e.session_date or e.created_at.date()).isoformat()
            folder_name = "DM only" if e.kind == EntryKind.dm_private.value else "Chronicle"
            name = safe_name(f"{day} {e.title}", jtaken)
            kind = {"official": "recap", "recollection": "player account", "dm_private": "DM only"}[e.kind]
            z.writestr(f"{folder_name}/{name}.md", "\n".join([
                "---", f"date: {day}", f"kind: {kind}", f"author: {_yaml(authors.get(e.author_id, 'Unknown'))}",
                "---", "", f"# {e.title}", "", e.body.strip(), "",
            ]))
        z.writestr("README.md", (
            f"# {m.campaign.name}\n\nExported from Marches on {date.today().isoformat()} "
            f"by {user.display_name} ({'DM view' if m.is_dm else 'player view'}).\n\n"
            "Open this folder as an Obsidian vault. Wiki pages are under Wiki/, session notes under "
            "Chronicle/. Links between pages use Obsidian's [[...]] syntax.\n"
        ))
    audit(db, "export.vault", actor_id=user.id, campaign_id=campaign_id, pages=len(pages))
    db.commit()
    fname = safe_name(m.campaign.name, set()).replace(" ", "-")
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{fname}-vault.zip"'})


CSV_FIELDS = ["name", "player", "status", "level", "xp", "class", "ancestry", "background", "sheet_url", "created"]


def _cell(v) -> str:
    # Spreadsheet formula injection: a leading = + - @ makes Excel run the cell.
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


@router.get("/campaigns/{campaign_id}/export/characters.csv")
def export_characters(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    m = get_membership(db, campaign_id, user)
    chars = list_characters(campaign_id, user, db)  # same visibility as the characters list
    currencies = sorted({k for c in chars for k in (c.balances or {}) if k != "xp"})
    attr_keys = sorted({k for c in chars for k in (c.attributes or {})})
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(CSV_FIELDS + currencies + attr_keys)
    for c in chars:
        row = [c.name, c.owner_name, c.status, c.level, c.xp, c.char_class, c.ancestry, c.background, c.sheet_url,
               c.created_at.date().isoformat()]
        row += [(c.balances or {}).get(k, "") if c.balances is not None else "" for k in currencies]
        row += [(c.attributes or {}).get(k, "") for k in attr_keys]
        w.writerow([_cell(v) for v in row])
    audit(db, "export.characters", actor_id=user.id, campaign_id=campaign_id, count=len(chars))
    db.commit()
    fname = safe_name(m.campaign.name, set()).replace(" ", "-")
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{fname}-characters.csv"'})
