"""XP totals for characters: starting XP plus the rewards ledger."""

import uuid

from sqlalchemy.orm import Session

from app.modules.characters.models import Character


def xp_totals(db: Session, chars: list[Character]) -> dict[uuid.UUID, int]:
    from app.modules.ledger.models import XP
    from app.modules.ledger.service import balances

    bal = balances(db, chars)
    return {c.id: bal.get(c.id, {}).get(XP, c.starting_xp) for c in chars}
