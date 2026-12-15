"""XP totals and levels for characters.

A campaign levels by XP (level comes from starting XP plus XP rewards) or by milestone (level comes
from the level the character started at plus "Milestone levels" handed out through the rewards
ledger). Both are recorded all the time, so a campaign can switch either way without losing history.
"""

import uuid

from sqlalchemy.orm import Session

from app.modules.characters.models import Character

MILESTONE = "milestone"
MAX_LEVEL = 20


def xp_totals(db: Session, chars: list[Character]) -> dict[uuid.UUID, int]:
    from app.modules.ledger.models import XP
    from app.modules.ledger.service import balances

    bal = balances(db, chars)
    return {c.id: bal.get(c.id, {}).get(XP, c.starting_xp) for c in chars}


def level_from_balance(campaign, c: Character, bal: dict[str, int]) -> int:
    """Level for one character, given its balances (from ledger.service.balances)."""
    from app.modules.ledger.models import LEVELS, XP
    from app.rulesets import get_ruleset

    rs = get_ruleset(campaign.ruleset_key)
    if campaign.progression == MILESTONE:
        return max(1, min(MAX_LEVEL, rs.level_for_xp(c.starting_xp) + bal.get(LEVELS, 0)))
    return rs.level_for_xp(bal.get(XP, c.starting_xp))


def levels(db: Session, campaign, chars: list[Character]) -> dict[uuid.UUID, int]:
    from app.modules.ledger.service import balances

    bal = balances(db, chars)
    return {c.id: level_from_balance(campaign, c, bal.get(c.id, {})) for c in chars}
