"""Ruleset plug-ins. The campaign core never imports a specific ruleset directly."""

from fastapi import HTTPException

from app.rulesets.base import Ruleset
from app.rulesets.dnd5e_2014 import DnD5e2014

_REGISTRY: dict[str, Ruleset] = {r.key: r for r in (DnD5e2014(),)}


def get_ruleset(key: str) -> Ruleset:
    try:
        return _REGISTRY[key]
    except KeyError:
        raise HTTPException(400, f"Unknown ruleset '{key}'") from None


def available_rulesets() -> list[Ruleset]:
    return list(_REGISTRY.values())
