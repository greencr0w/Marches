from bisect import bisect_right
from typing import Any

from app.rulesets.base import Ruleset

# PHB 2014 XP thresholds for levels 1-20.
XP_THRESHOLDS = [0, 300, 900, 2700, 6500, 14000, 23000, 34000, 48000, 64000,
                 85000, 100000, 120000, 140000, 165000, 195000, 225000, 265000, 305000, 355000]
ABILITIES = ("str", "dex", "con", "int", "wis", "cha")


class DnD5e2014(Ruleset):
    key = "dnd5e_2014"
    name = "D&D 5e (2014)"

    def level_for_xp(self, xp: int) -> int:
        return max(1, bisect_right(XP_THRESHOLDS, max(xp, 0)))

    def xp_ladder(self) -> list[int]:
        return list(XP_THRESHOLDS)

    def validate_character_data(self, data: dict[str, Any]) -> dict[str, Any]:
        scores = data.get("abilities", {})
        for k, v in scores.items():
            if k not in ABILITIES or not isinstance(v, int) or not 1 <= v <= 30:
                raise ValueError(f"Invalid ability score {k}={v!r}")
        return data
