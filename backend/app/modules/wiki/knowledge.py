"""Who knows what: pages and map markers that only some characters have found.

A "known" page or marker is shown to DMs and to the players whose characters are listed for it.
Adding characters notifies their players."""

import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.characters.models import Character
from app.modules.notifications.service import notify


def known_to_me(table, target_col, user_id: uuid.UUID):
    """Subquery of the targets (page or marker ids) one of the user's characters knows."""
    return (select(target_col).join(Character, Character.id == table.character_id)
            .where(Character.owner_id == user_id))


def known_by(db: Session, table, target_col, ids: list[uuid.UUID]) -> dict[uuid.UUID, list[Character]]:
    out: dict[uuid.UUID, list[Character]] = {i: [] for i in ids}
    if ids:
        for tid, ch in db.execute(select(target_col, Character).join(Character, Character.id == table.character_id)
                                  .where(target_col.in_(ids)).order_by(Character.name)):
            out[tid].append(ch)
    return out


def set_known(db: Session, table, target_field: str, target_id: uuid.UUID, campaign_id: uuid.UUID,
              character_ids: list[uuid.UUID]) -> list[Character]:
    """Replace who knows about a target. Returns the characters newly added."""
    ids = set(character_ids)
    chars = list(db.scalars(select(Character).where(Character.id.in_(ids), Character.campaign_id == campaign_id))) \
        if ids else []
    if len(chars) != len(ids):
        raise HTTPException(422, "Unknown character")
    col = getattr(table, target_field)
    before = set(db.scalars(select(table.character_id).where(col == target_id)))
    db.query(table).filter(col == target_id, table.character_id.not_in(ids or {uuid.uuid4()})).delete(
        synchronize_session=False)
    for ch in chars:
        if ch.id not in before:
            db.add(table(**{target_field: target_id, "character_id": ch.id}))
    return [ch for ch in chars if ch.id not in before]


def tell(db: Session, campaign_id: uuid.UUID, chars: list[Character], what: str, link: str) -> None:
    by_owner: dict[uuid.UUID, list[str]] = {}
    for ch in chars:
        if ch.owner_id:
            by_owner.setdefault(ch.owner_id, []).append(ch.name)
    for uid, names in by_owner.items():
        notify(db, uid, campaign_id, "knowledge.learned", f"{' and '.join(names)} learned of {what}.", link)
