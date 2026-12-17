"""D&D Beyond adapter.

D&D Beyond has no public API. A character whose sheet is set to Public can be read as JSON from the
character service that its own sheet uses. That endpoint is undocumented and has changed before
(v3, v4, v5), so everything here is defensive: the request URL is built from a numeric id only, the
response is size-capped, and the parser turns any section it can't read into a warning instead of
failing the import. An admin can switch the link route off with DDB_IMPORT_ENABLED=false; pasting the
JSON keeps working then.

Field names follow the v5 response as read by open-source importers (Foundry's DDB Importer and
others). Check them against a real sheet when the endpoint changes.
"""

import json
import logging
import re
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.core.config import get_settings
from app.integrations.sheets.base import (
    ClassLevel,
    HomebrewEntry,
    MagicItem,
    ParsedSheet,
    SheetImportError,
    SheetProvider,
    SheetSnapshot,
    Spell,
)

MAX_BYTES = 5 * 1024 * 1024
TIMEOUT = httpx.Timeout(10.0, connect=5.0)
USER_AGENT = "Mozilla/5.0 (compatible; Marches/0.1; self-hosted campaign tool; imports one public character on request)"
HEADERS = {"User-Agent": USER_AGENT, "Accept": "application/json, text/plain, */*", "Accept-Language": "en"}
MAX_REDIRECTS = 3

ABILITY_IDS = {1: "str", 2: "dex", 3: "con", 4: "int", 5: "wis", 6: "cha"}
ABILITY_SUBTYPES = {
    "strength-score": "str", "dexterity-score": "dex", "constitution-score": "con",
    "intelligence-score": "int", "wisdom-score": "wis", "charisma-score": "cha",
}
ARMOR_LIGHT, ARMOR_MEDIUM, ARMOR_HEAVY, ARMOR_SHIELD = 1, 2, 3, 4
AC_OVERRIDE_TYPE = 1  # characterValues typeId for a manual AC override

_LINK = re.compile(
    r"^(?:https?://)?(?:www\.)?(?:dndbeyond\.com|ddb\.ac)/(?:profile/[^/?#]+/)?characters/(\d{1,12})(?:[/?#].*)?$",
    re.IGNORECASE,
)
_BARE_ID = re.compile(r"^\d{1,12}$")
log = logging.getLogger(__name__)
_AVATAR_HOSTS = ("dndbeyond.com", "media-waterdeep.cursecdn.com")


def mod(score: int) -> int:
    return (score - 10) // 2


def _num(v: Any, default: int = 0) -> int:
    if isinstance(v, bool):
        return default
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        return int(v)
    if isinstance(v, str) and re.fullmatch(r"-?\d+", v.strip()):
        return int(v)
    return default


def _d(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


def _l(v: Any) -> list[Any]:
    return v if isinstance(v, list) else []


def _s(v: Any, limit: int = 200) -> str:
    return v.strip()[:limit] if isinstance(v, str) else ""


class DndBeyond(SheetProvider):
    key = "dndbeyond"
    name = "D&D Beyond"

    # ---- reading ------------------------------------------------------------------------------

    def parse_ref(self, ref: str) -> str:
        ref = (ref or "").strip()
        m = _LINK.match(ref)
        if m:
            return str(int(m.group(1)))
        if _BARE_ID.match(ref):
            return str(int(ref))
        raise SheetImportError(
            "bad_link", "That isn't a D&D Beyond character link. It should look like "
            "https://www.dndbeyond.com/characters/12345678.", status=400,
        )

    def canonical_url(self, external_id: str) -> str:
        return f"https://www.dndbeyond.com/characters/{external_id}"

    def fetch(self, external_id: str) -> dict[str, Any]:
        s = get_settings()
        if not s.ddb_import_enabled:
            raise SheetImportError(
                "disabled", "Importing by link is switched off on this server. Paste the sheet's JSON instead.",
                status=503,
            )
        if not _BARE_ID.match(external_id):
            raise SheetImportError("bad_link", "Not a D&D Beyond character id", status=400)
        url = s.ddb_character_api.rstrip("/") + "/" + external_id
        try:
            with httpx.Client(timeout=TIMEOUT, follow_redirects=False, headers=HEADERS) as client:
                status, body, ctype = self._get(client, url)
        except SheetImportError:
            raise
        except httpx.HTTPError as exc:
            log.warning("D&D Beyond fetch for %s failed: %r", external_id, exc)
            raise SheetImportError(
                "unavailable", "Couldn't reach D&D Beyond from this server. Try again later, or paste the sheet's "
                "JSON instead.", status=502,
            ) from None
        payload: Any = None
        try:
            payload = json.loads(bytes(body))
        except ValueError:
            pass
        if status != 200:
            log.warning("D&D Beyond answered %s for character %s (%s): %r", status, external_id, ctype,
                        bytes(body[:300]))
        if status in (401, 403):
            if isinstance(payload, dict):
                # The character service's own refusal: the sheet isn't Public.
                raise SheetImportError(
                    "not_public", "D&D Beyond won't share this sheet. In D&D Beyond open the character, choose "
                    "Manage > Character Settings, set Character Privacy to Public, then try again.",
                )
            # A web page, not the service's JSON: a firewall or bot check in front of it.
            raise SheetImportError(
                "blocked", "D&D Beyond is blocking requests from this server. Paste the sheet's JSON instead.",
                status=502,
            )
        if status == 404:
            raise SheetImportError("not_found", "D&D Beyond has no character with that id.")
        if status == 429 or status >= 500:
            raise SheetImportError(
                "unavailable", "D&D Beyond isn't answering right now. Try again later, or paste the "
                "sheet's JSON instead.", status=502,
            )
        if status != 200:
            raise SheetImportError("unavailable", f"D&D Beyond answered {status}. Paste the sheet's JSON instead.",
                                   status=502)
        if payload is None:
            # A bot-check page or an outage page instead of JSON.
            raise SheetImportError(
                "blocked", "D&D Beyond sent a web page instead of the character. Paste the sheet's JSON instead.",
                status=502,
            )
        return self.unwrap(payload)

    def _get(self, client: httpx.Client, url: str) -> tuple[int, bytearray, str]:
        """GET with a size cap, following at most a few redirects, and only to D&D Beyond's own hosts."""
        for _ in range(MAX_REDIRECTS + 1):
            with client.stream("GET", url) as r:
                if r.is_redirect and r.headers.get("location"):
                    nxt = str(r.url.join(r.headers["location"]))
                    p = urlsplit(nxt)
                    host = (p.hostname or "").lower()
                    if p.scheme != "https" or not (host == "dndbeyond.com" or host.endswith(".dndbeyond.com")):
                        log.warning("D&D Beyond redirected to an unexpected place: %s", nxt[:200])
                        raise SheetImportError("unavailable", "D&D Beyond sent the request somewhere unexpected. "
                                               "Paste the sheet's JSON instead.", status=502)
                    url = nxt
                    continue
                body = bytearray()
                for chunk in r.iter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_BYTES:
                        raise SheetImportError("too_large", "That sheet is too large to import.", status=502)
                return r.status_code, body, r.headers.get("content-type", "")
        raise SheetImportError("unavailable", "D&D Beyond redirected too many times. Paste the sheet's JSON instead.",
                               status=502)

    def unwrap(self, payload: Any) -> dict[str, Any]:
        """Accept the service's envelope ({"success": true, "data": {...}}) or the bare character."""
        if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
            if payload.get("success") is False:
                # D&D Beyond's refusal for a sheet that isn't Public ("Unauthorized Access Attempt").
                raise SheetImportError(
                    "not_public", "D&D Beyond won't share this sheet. In D&D Beyond open the character, choose "
                    "Manage > Character Settings, set Character Privacy to Public, then try again.",
                )
            payload = payload["data"]
        if not isinstance(payload, dict) or not _s(payload.get("name")):
            raise SheetImportError("bad_data", "That doesn't look like a D&D Beyond character.")
        return payload

    def portrait_allowed(self, url: str) -> bool:
        p = urlsplit(url)
        host = (p.hostname or "").lower()
        return p.scheme == "https" and p.port in (None, 443) and not p.username and any(
            host == h or host.endswith("." + h) for h in _AVATAR_HOSTS
        )

    # ---- parsing ------------------------------------------------------------------------------

    def parse(self, raw: dict[str, Any], fetched_at: datetime) -> ParsedSheet:
        warnings: list[str] = []
        homebrew: list[HomebrewEntry] = []
        ext_id = str(_num(raw.get("id"))) if _num(raw.get("id")) else ""

        def hb(kind: str, definition: Any, fallback: str = "") -> None:
            d = _d(definition)
            if d.get("isHomebrew"):
                homebrew.append(HomebrewEntry(kind=kind, name=_s(d.get("name")) or fallback or "Unnamed"))

        def section(label: str, fn, default):
            try:
                return fn()
            except Exception:  # noqa: BLE001  one unreadable section shouldn't sink the import
                warnings.append(f"Couldn't read {label}; check it by hand.")
                return default

        # Ancestry, background
        race = _d(raw.get("race"))
        ancestry = _s(race.get("fullName")) or _s(race.get("baseName"))
        if race.get("isHomebrew"):
            homebrew.append(HomebrewEntry(kind="race", name=ancestry or "Unnamed"))
        bg = _d(raw.get("background"))
        bg_def = _d(bg.get("definition"))
        background = _s(bg_def.get("name")) or _s(_d(bg.get("customBackground")).get("name"))
        hb("background", bg_def)

        # Classes
        def classes() -> list[ClassLevel]:
            out = []
            for cl in _l(raw.get("classes")):
                cl = _d(cl)
                d = _d(cl.get("definition"))
                sub = _d(cl.get("subclassDefinition"))
                hb("class", d)
                hb("subclass", sub)
                out.append(ClassLevel(name=_s(d.get("name"), 80) or "Unknown", subclass=_s(sub.get("name"), 80),
                                      level=max(0, min(20, _num(cl.get("level"))))))
            out.sort(key=lambda c: -c.level)
            return out

        cls = section("classes", classes, [])
        level = max(0, min(20, sum(c.level for c in cls)))
        if not cls:
            warnings.append("No classes found on the sheet.")

        mods = _d(raw.get("modifiers"))
        inventory = [_d(i) for i in _l(raw.get("inventory"))]
        active_items = {
            _num(_d(i.get("definition")).get("id"))
            for i in inventory
            if i.get("equipped") and (i.get("isAttuned") or not _d(i.get("definition")).get("canAttune"))
        }

        def all_modifiers() -> list[dict[str, Any]]:
            out = []
            for source, items in mods.items():
                for m in _l(items):
                    m = _d(m)
                    if source == "item" and _num(m.get("componentId")) not in active_items:
                        continue  # an item's bonus only counts while it's worn (and attuned, if it needs it)
                    out.append(m)
            return out

        modifiers = section("modifiers", all_modifiers, [])

        # Ability scores: base, plus bonuses (race, feats, items...), "set" effects, then the
        # sheet's own bonus and override boxes.
        def abilities() -> dict[str, int]:
            scores = {ABILITY_IDS[_num(s.get("id"))]: _num(s.get("value"), 10)
                      for s in map(_d, _l(raw.get("stats"))) if _num(s.get("id")) in ABILITY_IDS}
            if len(scores) != 6:
                raise ValueError("missing stats")
            sets: dict[str, int] = {}
            for m in modifiers:
                key = ABILITY_SUBTYPES.get(_s(m.get("subType")))
                if not key:
                    continue
                if m.get("type") == "bonus":
                    scores[key] += _num(m.get("value"))
                elif m.get("type") == "set":
                    sets[key] = max(sets.get(key, 0), _num(m.get("value")))
            for s in map(_d, _l(raw.get("bonusStats"))):
                if _num(s.get("id")) in ABILITY_IDS and s.get("value") is not None:
                    scores[ABILITY_IDS[_num(s.get("id"))]] += _num(s.get("value"))
            for k, v in sets.items():
                scores[k] = max(scores[k], v)
            for s in map(_d, _l(raw.get("overrideStats"))):
                if _num(s.get("id")) in ABILITY_IDS and s.get("value") is not None:
                    scores[ABILITY_IDS[_num(s.get("id"))]] = _num(s.get("value"))
            return {k: max(1, min(30, scores[k])) for k in ABILITY_IDS.values()}

        ab = section("ability scores", abilities, {})

        # Hit points
        def hp() -> int | None:
            if raw.get("overrideHitPoints") is not None:
                return _num(raw.get("overrideHitPoints"))
            if raw.get("baseHitPoints") is None or "con" not in ab:
                return None
            per_level = sum(_num(m.get("value")) for m in modifiers
                            if m.get("type") == "bonus" and m.get("subType") == "hit-points-per-level")
            flat = sum(_num(m.get("value")) for m in modifiers
                       if m.get("type") == "bonus" and m.get("subType") == "hit-points")
            total = (_num(raw.get("baseHitPoints")) + _num(raw.get("bonusHitPoints"))
                     + (mod(ab["con"]) + per_level) * max(level, 1) + flat)
            return max(1, total)

        hp_max = section("hit points", hp, None)

        # Armour class. D&D Beyond doesn't store the number it shows, so this is an estimate unless
        # the sheet has a manual override.
        def armor_class() -> tuple[int | None, bool]:
            for cv in map(_d, _l(raw.get("characterValues"))):
                if _num(cv.get("typeId")) == AC_OVERRIDE_TYPE and cv.get("value") is not None:
                    return _num(cv.get("value")), False
            if "dex" not in ab:
                return None, True
            dex = mod(ab["dex"])
            armor = shield = None
            for i in inventory:
                d = _d(i.get("definition"))
                if not i.get("equipped"):
                    continue
                t = _num(d.get("armorTypeId"))
                if t == ARMOR_SHIELD:
                    shield = d
                elif t in (ARMOR_LIGHT, ARMOR_MEDIUM, ARMOR_HEAVY):
                    armor = d
            if armor:
                t = _num(armor.get("armorTypeId"))
                base = _num(armor.get("armorClass"), 10) + (dex if t == ARMOR_LIGHT else min(dex, 2) if t == ARMOR_MEDIUM else 0)
            else:
                base = 10 + dex
                for m in modifiers:  # Unarmoured Defence (barbarian CON, monk WIS)
                    if m.get("subType") == "unarmored-armor-class" and _num(m.get("statId")) in ABILITY_IDS:
                        if _num(m.get("statId")) == 5 and shield:
                            continue  # the monk's version doesn't work with a shield
                        base += mod(ab.get(ABILITY_IDS[_num(m.get("statId"))], 10))
                        break
            if shield:
                base += _num(shield.get("armorClass"), 2)
            base += sum(_num(m.get("value")) for m in modifiers
                        if m.get("type") == "bonus" and m.get("subType") == "armor-class")
            if armor:
                base += sum(_num(m.get("value")) for m in modifiers
                            if m.get("type") == "bonus" and m.get("subType") == "armored-armor-class")
            return base, True

        ac, ac_est = section("armour class", armor_class, (None, True))

        def speed() -> int | None:
            walk = _d(_d(race.get("weightSpeeds")).get("normal")).get("walk")
            if walk is None:
                return None
            bonus = sum(_num(m.get("value")) for m in modifiers
                        if m.get("type") == "bonus" and m.get("subType") in ("speed", "speed-walking"))
            return _num(walk) + bonus

        spd = section("speed", speed, None)

        cur = _d(raw.get("currencies"))
        currencies = {k: max(0, _num(cur.get(k))) for k in ("cp", "sp", "ep", "gp", "pp")}

        def magic_items() -> list[MagicItem]:
            out = []
            for i in inventory:
                d = _d(i.get("definition"))
                hb("item", d)
                if d.get("magic"):
                    out.append(MagicItem(name=_s(d.get("name"), 120) or "Unnamed item", rarity=_s(d.get("rarity"), 30),
                                         attuned=bool(i.get("isAttuned")), equipped=bool(i.get("equipped")),
                                         homebrew=bool(d.get("isHomebrew"))))
            return out

        items = section("inventory", magic_items, [])

        def spells() -> list[Spell]:
            seen: dict[str, Spell] = {}
            groups = [_l(_d(cs).get("spells")) for cs in _l(raw.get("classSpells"))]
            groups += [_l(v) for v in _d(raw.get("spells")).values()]
            for group in groups:
                for sp in map(_d, group):
                    d = _d(sp.get("definition"))
                    name = _s(d.get("name"), 120)
                    if not name:
                        continue
                    hb("spell", d)
                    seen.setdefault(name.lower(), Spell(name=name, level=max(0, min(9, _num(d.get("level"))))))
            return sorted(seen.values(), key=lambda s: (s.level, s.name))

        spell_list = section("spells", spells, [])

        def feats() -> list[str]:
            out = []
            for f in map(_d, _l(raw.get("feats"))):
                d = _d(f.get("definition"))
                hb("feat", d)
                if _s(d.get("name")):
                    out.append(_s(d.get("name"), 120))
            return sorted(set(out))

        feat_list = section("feats", feats, [])

        if ac is not None and ac_est:
            warnings.append("AC is worked out from equipped armour and bonuses; check it against the sheet.")

        snap = SheetSnapshot(
            provider=self.key, external_id=ext_id, url=self.canonical_url(ext_id) if ext_id else "",
            fetched_at=fetched_at, name=_s(raw.get("name"), 120), ancestry=ancestry[:80],
            background=background[:80], classes=cls, level=level, xp=max(0, _num(raw.get("currentXp"))),
            abilities=ab, hp_max=hp_max, ac=ac, ac_estimated=ac_est and ac is not None, speed=spd,
            currencies=currencies, magic_items=items, item_count=len(inventory), spells=spell_list,
            feats=feat_list, homebrew=_dedupe(homebrew), warnings=warnings,
        )
        notes = _d(raw.get("notes"))
        avatar = _s(_d(raw.get("decorations")).get("avatarUrl"), 500) or _s(raw.get("avatarUrl"), 500)
        return ParsedSheet(
            snapshot=snap, backstory=_s(notes.get("backstory"), 20_000),
            avatar_url=avatar if self.portrait_allowed(avatar) else "",
        )


def _dedupe(entries: list[HomebrewEntry]) -> list[HomebrewEntry]:
    seen, out = set(), []
    for e in entries:
        if (e.kind, e.name) not in seen:
            seen.add((e.kind, e.name))
            out.append(e)
    return out
