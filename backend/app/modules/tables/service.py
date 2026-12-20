"""Rolling random tables: weights, inline dice and tables inside tables."""

import random
import re
from collections.abc import Callable

from app.modules.characters import dice

DICE = re.compile(r"\{([^{}]{1,20})\}")
NESTED = re.compile(r"\[\[([^\[\]]{1,120})\]\]")
MAX_DEPTH = 3

_rng = random.SystemRandom()


def pick(entries: list[dict], rng: random.Random = _rng) -> str:
    pool = [e for e in entries if e.get("weight", 1) > 0 and e.get("text")]
    if not pool:
        return ""
    return rng.choices([e["text"] for e in pool], weights=[e.get("weight", 1) for e in pool])[0]


def expand(text: str, lookup: Callable[[str], list[dict] | None], depth: int = 0) -> str:
    """Roll "{2d6}" and "[[Other table]]" inside an entry. Unknown tables and bad dice stay as written."""

    def roll_dice(m: re.Match) -> str:
        try:
            return str(dice.roll(dice.parse(m.group(1)))["total"])
        except ValueError:
            return m.group(0)

    def roll_table(m: re.Match) -> str:
        entries = lookup(m.group(1).strip())
        if entries is None or depth >= MAX_DEPTH:
            return m.group(1)
        return expand(pick(entries), lookup, depth + 1)

    return DICE.sub(roll_dice, NESTED.sub(roll_table, text))


def happens(chance: int, rng: random.Random = _rng) -> bool:
    return chance >= 100 or rng.randrange(100) < chance


def matches_terrain(terrains: list[str], tile_key: str | None, tile_category: str | None) -> bool:
    if not terrains:
        return True
    want = {t.strip().lower() for t in terrains}
    return bool(want & {x.lower() for x in (tile_key, tile_category) if x})
