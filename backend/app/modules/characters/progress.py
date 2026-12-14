"""XP and money totals for characters. Starting values plus the rewards ledger (added in 2c)."""

import uuid

from sqlalchemy.orm import Session

from app.modules.characters.models import Character


def xp_totals(db: Session, chars: list[Character]) -> dict[uuid.UUID, int]:
    return {c.id: c.starting_xp for c in chars}
