"""Rename-safe links in wiki text.

Editors write [[Page title]], [[Page title|shown text]], [[@Character name]] or [[@Name|shown text]].
On save these are stored as [[page:<id>]] / [[character:<id>]] tokens (keeping any shown text), so
renaming a page or character never breaks a link. Editors get the text back with current names.
A [[Title]] that matches nothing stays as typed: a "wanted page" a DM can create later.
"""

import re
import uuid
from collections.abc import Callable

TOKEN = re.compile(r"\[\[([^\[\]|\n]{1,200}?)(?:\|([^\[\]\n]{0,200}))?\]\]")
ID_TARGET = re.compile(r"^(page|character):([0-9a-fA-F-]{36})$")


def parse_id(target: str) -> tuple[str, uuid.UUID] | None:
    m = ID_TARGET.match(target.strip())
    if not m:
        return None
    try:
        return m.group(1), uuid.UUID(m.group(2))
    except ValueError:
        return None


def stored_ids(body: str) -> set[tuple[str, uuid.UUID]]:
    out = set()
    for m in TOKEN.finditer(body):
        parsed = parse_id(m.group(1))
        if parsed:
            out.add(parsed)
    return out


def to_storage(
    body: str,
    page_by_title: Callable[[str], uuid.UUID | None],
    char_by_name: Callable[[str], uuid.UUID | None],
    known: Callable[[str, uuid.UUID], bool],
) -> tuple[str, set[tuple[str, uuid.UUID]], list[str]]:
    """Turn editor text into stored text. Returns (body, link targets, unresolved titles)."""
    links: set[tuple[str, uuid.UUID]] = set()
    unresolved: list[str] = []

    def sub(m: re.Match) -> str:
        target, label = m.group(1).strip(), m.group(2)
        suffix = f"|{label}" if label is not None and label.strip() else ""
        parsed = parse_id(target)
        if parsed:
            if known(*parsed):
                links.add(parsed)
                return f"[[{parsed[0]}:{parsed[1]}{suffix}]]"
            return m.group(0)
        if target.startswith("@"):
            cid = char_by_name(target[1:].strip())
            if cid:
                links.add(("character", cid))
                return f"[[character:{cid}{suffix}]]"
        else:
            pid = page_by_title(target)
            if pid:
                links.add(("page", pid))
                return f"[[page:{pid}{suffix}]]"
        if target not in unresolved:
            unresolved.append(target)
        return m.group(0)

    return TOKEN.sub(sub, body), links, unresolved


def to_edit(body: str, names: dict[tuple[str, uuid.UUID], str]) -> str:
    """Stored text back to editor text, using current names. Unknown ids stay as tokens."""

    def sub(m: re.Match) -> str:
        parsed = parse_id(m.group(1))
        if not parsed or parsed not in names:
            return m.group(0)
        name = names[parsed]
        prefix = "@" if parsed[0] == "character" else ""
        label = m.group(2)
        return f"[[{prefix}{name}|{label}]]" if label is not None and label.strip() else f"[[{prefix}{name}]]"

    return TOKEN.sub(sub, body)


def unresolved_titles(body: str) -> list[str]:
    out: list[str] = []
    for m in TOKEN.finditer(body):
        t = m.group(1).strip()
        if not parse_id(t) and not t.startswith("@") and t not in out:
            out.append(t)
    return out
