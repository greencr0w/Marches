"""Read a westmarches.games export (its CSV and Markdown files, loose or zipped) into plain records.

westmarches.games doesn't document its export columns, so nothing here depends on exact names:
each column is matched against a list of likely spellings (case, spaces and punctuation ignored),
and each CSV is recognised by its file name first and its columns second. Marches' own
characters.csv export reads back the same way. Anything that can't be placed is reported, never
silently dropped.
"""
import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import PurePosixPath

MAX_FILES = 3000
MAX_TOTAL_BYTES = 60 * 1024 * 1024  # uncompressed, across every file
MAX_FILE_BYTES = 5 * 1024 * 1024


class ImportError_(ValueError):  # trailing _ avoids shadowing the builtin
    pass


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


# Normalised header spellings for each field we understand.
ALIASES: dict[str, tuple[str, ...]] = {
    # characters
    "name": ("name", "charactername", "character", "pc", "pcname"),
    "player": ("player", "playername", "owner", "user", "username", "discord", "discordname", "discorduser",
               "member"),
    "status": ("status", "state"),
    "level": ("level", "lvl", "characterlevel", "totallevel"),
    "xp": ("xp", "exp", "experience", "experiencepoints", "totalxp"),
    "gold": ("gold", "gp", "goldpieces", "coins", "money"),
    "class": ("class", "classes", "charclass", "classlevel", "classandlevel"),
    "ancestry": ("ancestry", "race", "species", "lineage", "heritage"),
    "background": ("background",),
    "sheet_url": ("sheeturl", "sheet", "sheetlink", "link", "url", "dndbeyond", "ddb", "characterurl",
                  "charactersheet"),
    "biography": ("bio", "biography", "description", "backstory", "notes"),
    # adventures
    "title": ("title", "adventure", "adventurename", "adventuretitle", "session", "sessiontitle", "quest",
              "name"),
    "date": ("date", "when", "start", "starts", "startsat", "startdate", "starttime", "datetime", "scheduled",
             "sessiondate", "playedon", "played"),
    "dm": ("dm", "gm", "dmname", "gmname", "gamemaster", "dungeonmaster", "host", "runby", "author"),
    "summary": ("summary", "description", "pitch", "recap", "report", "notes", "details"),
    "party": ("players", "characters", "party", "participants", "attendees", "pcs", "roster"),
    "tags": ("tags", "tag", "labels", "type"),
    "duration": ("duration", "durationminutes", "length", "minutes"),
    "level_min": ("minlevel", "levelmin", "lowestlevel"),
    "level_max": ("maxlevel", "levelmax", "highestlevel"),
    # rewards
    "reason": ("reason", "note", "comment", "description", "for", "source", "award", "memo"),
    "adventure": ("adventure", "adventuretitle", "session", "quest"),
}


def _columns(headers: list[str], wanted: tuple[str, ...]) -> dict[str, str]:
    """{our field: their header} for the first header matching each field."""
    by_norm = {}
    for h in headers:
        by_norm.setdefault(_norm(h), h)
    out = {}
    for f in wanted:
        for alias in ALIASES[f]:
            if alias in by_norm and by_norm[alias] not in out.values():
                out[f] = by_norm[alias]
                break
    return out


@dataclass
class CharacterRow:
    name: str
    player: str = ""
    status: str = ""
    level: int | None = None
    xp: int | None = None
    gold: int | None = None
    char_class: str = ""
    ancestry: str = ""
    background: str = ""
    sheet_url: str = ""
    biography: str = ""
    source: str = ""


@dataclass
class AdventureRow:
    title: str
    when: datetime | None = None
    dm: str = ""
    summary: str = ""
    party: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    duration: int | None = None
    level_min: int | None = None
    level_max: int | None = None
    source: str = ""


@dataclass
class RewardRow:
    character: str
    amounts: dict[str, int]  # "xp" / "gold"
    reason: str = ""
    when: datetime | None = None
    adventure: str = ""
    source: str = ""


@dataclass
class PageRow:
    title: str
    body: str
    dm_notes: str = ""
    category: str = ""
    summary: str = ""
    visibility: str | None = None  # None = no marker in the file
    page_type: str = "lore"
    attributes: dict[str, str] = field(default_factory=dict)
    source: str = ""


@dataclass
class Bundle:
    characters: list[CharacterRow] = field(default_factory=list)
    adventures: list[AdventureRow] = field(default_factory=list)
    rewards: list[RewardRow] = field(default_factory=list)
    pages: list[PageRow] = field(default_factory=list)
    skipped_files: list[dict] = field(default_factory=list)  # {"file", "reason"}
    warnings: list[str] = field(default_factory=list)


# ---- values --------------------------------------------------------------------


def to_int(v: str) -> int | None:
    v = (v or "").strip().replace(",", "").replace("_", "")
    m = re.match(r"^[-+]?\d+(\.\d+)?", v)
    return int(float(m.group(0))) if m else None


_DATE_FORMATS = (
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y/%m/%d %H:%M", "%Y/%m/%d",
    "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%d %B %Y %H:%M",
)


def to_datetime(v: str) -> datetime | None:
    """ISO 8601 and a few spelled-out forms. Slash dates like 03/04/2025 are ambiguous (day or month
    first) so only year-first ones are read."""
    v = (v or "").strip()
    if not v:
        return None
    try:
        d = datetime.fromisoformat(v)
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        pass
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(v, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    if re.fullmatch(r"\d{10}(\.\d+)?", v):  # unix seconds
        return datetime.fromtimestamp(float(v), UTC)
    return None


def split_list(v: str) -> list[str]:
    parts = re.split(r"[;|\n]" if re.search(r"[;|\n]", v or "") else r",", v or "")
    out = []
    for p in parts:
        p = re.sub(r"\s*\([^)]*\)\s*$", "", p.strip())  # "Brakka (Sam)" -> "Brakka"
        p = p.strip().lstrip("@").strip()
        if p and p not in out:
            out.append(p)
    return out


# ---- CSV --------------------------------------------------------------------------


def _kind_of(path: str, headers: list[str]) -> str | None:
    n = _norm(PurePosixPath(path).stem)
    hs = {_norm(h) for h in headers}

    def has(f: str) -> bool:
        return any(a in hs for a in ALIASES[f])

    if any(w in n for w in ("reward", "ledger", "transaction", "award", "xplog", "goldlog")):
        return "rewards"
    if "inventor" in n or "item" in n or "market" in n or "shop" in n:
        return None
    if "adventure" in n or "session" in n or "quest" in n:
        return "adventures"
    if "character" in n or n in ("pcs", "roster"):
        return "characters"
    # No hint in the name: go by columns.
    if has("party") or (has("dm") and has("date")):
        return "adventures"
    if has("class") or has("ancestry") or has("level") or has("sheet_url"):
        return "characters"
    if has("reason") and (has("xp") or has("gold")):
        return "rewards"
    return None


def _read_csv(text: str) -> tuple[list[str], list[dict[str, str]]]:
    text = text.lstrip("﻿")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    headers = [h for h in (reader.fieldnames or []) if h]
    rows = [{k: (v or "").strip() if isinstance(v, str) else "" for k, v in r.items() if k} for r in reader]
    return headers, rows


def _unquote(v: str) -> str:
    # Marches' own export prefixes cells that start with = + - @ with ' (formula-injection guard).
    return v[1:] if v[:2] in ("'=", "'+", "'-", "'@") else v


def _getter(row: dict[str, str], cols: dict[str, str], unquote: bool = False):
    def g(f: str) -> str:
        v = row.get(cols.get(f, ""), "") or ""
        return _unquote(v) if unquote else v

    return g


def parse_csv(path: str, text: str, b: Bundle) -> None:
    headers, rows = _read_csv(text)
    kind = _kind_of(path, headers)
    if kind is None:
        b.skipped_files.append({"file": path, "reason": "Not a characters, adventures or rewards table"})
        return
    if kind == "characters":
        cols = _columns(headers, ("name", "player", "status", "level", "xp", "gold", "class", "ancestry",
                                  "background", "sheet_url", "biography"))
        if "name" not in cols:
            b.skipped_files.append({"file": path, "reason": "No character name column"})
            return
        for r in rows:
            g = _getter(r, cols, unquote=True)
            if not g("name"):
                continue
            b.characters.append(CharacterRow(
                name=g("name")[:120], player=g("player"), status=g("status").lower(), level=to_int(g("level")),
                xp=to_int(g("xp")), gold=to_int(g("gold")), char_class=g("class")[:120], ancestry=g("ancestry")[:80],
                background=g("background")[:80], sheet_url=g("sheet_url")[:500], biography=g("biography"),
                source=path,
            ))
    elif kind == "adventures":
        cols = _columns(headers, ("title", "date", "dm", "summary", "party", "tags", "duration", "level_min",
                                  "level_max"))
        if "title" not in cols:
            b.skipped_files.append({"file": path, "reason": "No adventure title column"})
            return
        for r in rows:
            g = _getter(r, cols)
            if not g("title"):
                continue
            when = to_datetime(g("date"))
            if g("date") and when is None:
                b.warnings.append(f"{path}: couldn't read the date '{g('date')[:40]}' for “{g('title')[:80]}”")
            b.adventures.append(AdventureRow(
                title=g("title")[:160], when=when, dm=g("dm"), summary=g("summary"), party=split_list(g("party")),
                tags=split_list(g("tags"))[:20], duration=to_int(g("duration")), level_min=to_int(g("level_min")),
                level_max=to_int(g("level_max")), source=path,
            ))
    else:
        cols = _columns(headers, ("name", "xp", "gold", "reason", "date", "adventure"))
        if "name" not in cols or not ({"xp", "gold"} & set(cols)):
            b.skipped_files.append({"file": path, "reason": "A rewards table needs a character and an XP or gold column"})
            return
        for r in rows:
            g = _getter(r, cols)
            amounts = {k: n for k in ("xp", "gold") if (n := to_int(g(k)))}
            if not g("name") or not amounts:
                continue
            b.rewards.append(RewardRow(
                character=g("name"), amounts=amounts, reason=g("reason")[:500], when=to_datetime(g("date")),
                adventure=g("adventure"), source=path,
            ))


# ---- Markdown -------------------------------------------------------------------

_FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", re.DOTALL)
_DM_HEADING = re.compile(r"^#{1,6}\s*(gm|dm)[ -]?(notes?|only|secrets?)\b.*$|^#{1,6}\s*secrets?\s*$", re.IGNORECASE | re.MULTILINE)
_PAGE_TYPES = {"npc": "npc", "character": "npc", "person": "npc", "place": "place", "location": "place",
               "region": "place", "settlement": "place", "faction": "faction", "organisation": "faction",
               "organization": "faction", "group": "faction", "item": "item", "artifact": "item", "lore": "lore",
               "history": "lore", "folder": "folder"}


def _front_matter(text: str) -> tuple[dict[str, str], str]:
    m = _FRONT.match(text)
    if not m:
        return {}, text
    meta: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.startswith((" ", "\t", "-")):
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip().strip("'\"")
    return meta, text[m.end():]


def _truthy(v: str) -> bool:
    return v.strip().lower() in ("true", "yes", "1", "on")


def parse_markdown(path: str, text: str, b: Bundle) -> None:
    p = PurePosixPath(path)
    if p.name.lower() in ("readme.md", "index.md") and len(p.parts) <= 2:
        b.skipped_files.append({"file": path, "reason": "Export notes, not a wiki page"})
        return
    meta, body = _front_matter(text.lstrip("﻿"))
    title = meta.get("title") or ""
    h1 = re.match(r"\s*#\s+(.+)\n?", body)
    if not title and h1:
        title = h1.group(1).strip()
    if h1 and h1.group(1).strip() == title:
        body = body[h1.end():]
    title = (title or p.stem).strip()[:160]
    visibility = None
    vis = (meta.get("visibility") or meta.get("access") or "").lower()
    if any(_truthy(meta.get(k, "")) for k in ("gm_only", "gmonly", "dm_only", "dmonly", "secret", "hidden",
                                               "private")) or vis in ("gm", "dm", "gm only", "dm only",
                                                                       "gm-only", "dm-only", "private", "hidden"):
        visibility = "dm"
    elif _truthy(meta.get("draft", "")) or meta.get("status", "").lower() == "draft" or vis == "draft":
        visibility = "draft"
    elif vis in ("public", "players", "published", "everyone") or _truthy(meta.get("published", "")):
        visibility = "players"
    dm_notes = ""
    m = _DM_HEADING.search(body)
    if m:  # everything from a "GM notes" heading on goes to the DM-notes box
        dm_notes = body[m.end():].strip()
        body = body[:m.start()]
    folder = [part for part in p.parts[:-1] if _norm(part) not in ("wiki", "pages", "articles", "export")]
    category = (meta.get("category") or (folder[-1] if folder else ""))[:60]
    ptype = _PAGE_TYPES.get((meta.get("type") or meta.get("template") or "").lower(), "lore")
    if ptype == "lore" and category:
        ptype = _PAGE_TYPES.get(category.lower().rstrip("s"), "lore")
    skip = {"title", "visibility", "access", "gm_only", "gmonly", "dm_only", "dmonly", "secret", "hidden",
            "private", "draft", "status", "published", "category", "type", "template", "summary", "tags",
            "aliases", "created", "updated", "id"}
    attrs = {k.title()[:40]: v[:200] for k, v in meta.items() if k not in skip and v}
    b.pages.append(PageRow(
        title=title, body=body.strip()[:200_000], dm_notes=dm_notes[:100_000], category=category,
        summary=(meta.get("summary") or "")[:500], visibility=visibility, page_type=ptype,
        attributes=dict(list(attrs.items())[:20]), source=path,
    ))


# ---- files ---------------------------------------------------------------------------


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def _add(path: str, data: bytes, b: Bundle) -> None:
    low = path.lower()
    if PurePosixPath(path).name.startswith(".") or "__macosx" in low:
        return
    if len(data) > MAX_FILE_BYTES:
        b.skipped_files.append({"file": path, "reason": "Larger than 5 MB"})
    elif low.endswith((".csv", ".tsv")):
        parse_csv(path, _decode(data), b)
    elif low.endswith((".md", ".markdown")):
        parse_markdown(path, _decode(data), b)
    elif low.endswith(".json"):
        b.skipped_files.append({"file": path, "reason": "JSON isn't read yet; use the CSV and Markdown files"})
    else:
        b.skipped_files.append({"file": path, "reason": "Not a CSV or Markdown file"})


def read_files(files: list[tuple[str, bytes]]) -> Bundle:
    """files: (name, bytes) as uploaded. Zips are opened (one level deep)."""
    b = Bundle()
    count = total = 0
    for name, data in files:
        if name.lower().endswith(".zip"):
            try:
                z = zipfile.ZipFile(io.BytesIO(data))
            except zipfile.BadZipFile:
                raise ImportError_(f"{name} isn't a readable zip file") from None
            for info in z.infolist():
                if info.is_dir():
                    continue
                count += 1
                total += info.file_size
                if count > MAX_FILES or total > MAX_TOTAL_BYTES:
                    raise ImportError_("That export is too large to import in one go (3,000 files / 60 MB)")
                if info.file_size > MAX_FILE_BYTES:
                    b.skipped_files.append({"file": info.filename, "reason": "Larger than 5 MB"})
                    continue
                _add(info.filename, z.read(info), b)
        else:
            count += 1
            total += len(data)
            if count > MAX_FILES or total > MAX_TOTAL_BYTES:
                raise ImportError_("That export is too large to import in one go (3,000 files / 60 MB)")
            _add(name, data, b)
    return b
