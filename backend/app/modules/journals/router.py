import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, Membership, get_membership, require
from app.core.events import publish
from app.modules.adventures.models import Adventure
from app.modules.campaigns.models import Role
from app.modules.discord.outbox import post as discord_post
from app.modules.discord.service import url as discord_url
from app.modules.hubs.gating import visible_ids
from app.modules.journals.models import EntryKind, EntryStatus, JournalEntry, JournalLink
from app.modules.journals.schemas import EntryIn, EntryOut, EntryPatch, KindT, ReviewIn, StatusT
from app.modules.maps.models import HexCell, HexMap, Visibility
from app.modules.users.models import User

router = APIRouter(tags=["journal"])

HEX = "hex"
ADVENTURE = "adventure"


def _visible_filter(m: Membership):
    """Which entries the caller may read. Drafts are only ever visible to their author."""
    own = JournalEntry.author_id == m.user.id
    if m.is_dm:
        return or_(own, JournalEntry.status != EntryStatus.draft.value)
    return or_(
        own,
        and_(
            JournalEntry.kind.in_([EntryKind.recollection.value, EntryKind.official.value]),
            JournalEntry.status == EntryStatus.approved.value,
        ),
    )


def _can_edit(e: JournalEntry, m: Membership) -> bool:
    if e.kind == EntryKind.recollection.value:
        # Player notes stay in the player's words; DMs review rather than rewrite them.
        return e.author_id == m.user.id
    return m.is_dm


def _hexes_visible_to(db: Session, m: Membership, hex_ids: set[uuid.UUID]) -> set[uuid.UUID]:
    if not hex_ids:
        return set()
    q = (
        select(HexCell.id)
        .join(HexMap, HexMap.id == HexCell.map_id)
        .where(HexCell.id.in_(hex_ids), HexMap.campaign_id == m.campaign.id)
    )
    if not m.is_dm:
        q = q.where(HexCell.visibility == Visibility.revealed.value, HexMap.visible_to_players.is_(True))
    return set(db.scalars(q))


def visible_adventure(db: Session, m: Membership, adventure_id: uuid.UUID | None) -> Adventure | None:
    if adventure_id is None:
        return None
    adv = db.get(Adventure, adventure_id)
    if adv is None or adv.campaign_id != m.campaign.id:
        return None
    if adv.id not in visible_ids(db, [adv], m.user.id, m.is_dm):
        return None
    return adv


def _out(db: Session, e: JournalEntry, m: Membership, names: dict[uuid.UUID, str] | None = None) -> EntryOut:
    link_ids = {link.entity_id for link in e.links if link.entity_type == HEX}
    adv_id = next((link.entity_id for link in e.links if link.entity_type == ADVENTURE), None)
    adv = visible_adventure(db, m, adv_id)
    if names is None:
        author = db.get(User, e.author_id) if e.author_id else None
        author_name = author.display_name if author else None
    else:
        author_name = names.get(e.author_id) if e.author_id else None
    return EntryOut(
        id=e.id, campaign_id=e.campaign_id, kind=e.kind, status=e.status, title=e.title, body=e.body,
        session_date=e.session_date, author_id=e.author_id, author_name=author_name, review_note=e.review_note,
        reviewed_by_id=e.reviewed_by_id, reviewed_at=e.reviewed_at, created_at=e.created_at,
        updated_at=e.updated_at, hex_ids=sorted(_hexes_visible_to(db, m, link_ids), key=str),
        adventure_id=adv.id if adv else None, adventure_title=adv.title if adv else None,
        can_edit=_can_edit(e, m),
        can_review=m.is_dm and e.kind == EntryKind.recollection.value and e.status == EntryStatus.submitted.value,
    )


_UNSET = object()


def _set_links(
    db: Session, e: JournalEntry, m: Membership, hex_ids: list[uuid.UUID] | None, adventure_id=_UNSET
) -> None:
    keep = [link for link in e.links]
    if hex_ids is not None:
        wanted = set(hex_ids)
        ok = _hexes_visible_to(db, m, wanted)
        if ok != wanted:
            raise HTTPException(422, "One or more linked hexes don't exist or aren't visible to you")
        keep = [link for link in keep if link.entity_type != HEX]
        keep += [JournalLink(entity_type=HEX, entity_id=h) for h in sorted(ok, key=str)]
    if adventure_id is not _UNSET:
        if adventure_id is not None and visible_adventure(db, m, adventure_id) is None:
            raise HTTPException(422, "That adventure doesn't exist or isn't visible to you")
        keep = [link for link in keep if link.entity_type != ADVENTURE]
        if adventure_id is not None:
            keep.append(JournalLink(entity_type=ADVENTURE, entity_id=adventure_id))
    e.links = keep


def _load(db: Session, entry_id: uuid.UUID, user: User) -> tuple[JournalEntry, Membership]:
    e = db.get(JournalEntry, entry_id)
    if e is None:
        raise HTTPException(404, "Entry not found")
    m = get_membership(db, e.campaign_id, user)
    visible = db.scalar(select(JournalEntry.id).where(JournalEntry.id == entry_id, _visible_filter(m)))
    if visible is None:
        raise HTTPException(404, "Entry not found")
    return e, m


@router.get("/campaigns/{campaign_id}/journal", response_model=list[EntryOut])
def list_entries(
    campaign_id: uuid.UUID,
    user: CurrentUser,
    db: DB,
    kind: KindT | None = None,
    status: StatusT | None = None,
    hex_id: uuid.UUID | None = None,
    adventure_id: uuid.UUID | None = None,
    q: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[EntryOut]:
    m = get_membership(db, campaign_id, user)
    stmt = select(JournalEntry).where(JournalEntry.campaign_id == campaign_id, _visible_filter(m))
    if kind:
        stmt = stmt.where(JournalEntry.kind == kind)
    if status:
        stmt = stmt.where(JournalEntry.status == status)
    if hex_id:
        stmt = stmt.where(
            JournalEntry.id.in_(
                select(JournalLink.entry_id).where(JournalLink.entity_type == HEX, JournalLink.entity_id == hex_id)
            )
        )
    if adventure_id:
        stmt = stmt.where(
            JournalEntry.id.in_(
                select(JournalLink.entry_id).where(
                    JournalLink.entity_type == ADVENTURE, JournalLink.entity_id == adventure_id
                )
            )
        )
    if q:
        like = f"%{q.strip()[:100]}%"
        stmt = stmt.where(or_(JournalEntry.title.ilike(like), JournalEntry.body.ilike(like)))
    stmt = stmt.order_by(JournalEntry.session_date.desc().nulls_last(), JournalEntry.created_at.desc())
    entries = list(db.scalars(stmt.limit(min(max(limit, 1), 200)).offset(max(offset, 0))))
    author_ids = {e.author_id for e in entries if e.author_id}
    names = (
        {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_(author_ids)))}
        if author_ids
        else {}
    )
    return [_out(db, e, m, names) for e in entries]


@router.get("/journal/{entry_id}", response_model=EntryOut)
def get_entry(entry_id: uuid.UUID, user: CurrentUser, db: DB) -> EntryOut:
    e, m = _load(db, entry_id, user)
    return _out(db, e, m)


@router.post("/campaigns/{campaign_id}/journal", response_model=EntryOut, status_code=201)
def create_entry(campaign_id: uuid.UUID, body: EntryIn, user: CurrentUser, db: DB) -> EntryOut:
    m = get_membership(db, campaign_id, user)
    if body.kind != EntryKind.recollection.value:
        require(m, Role.dm)
    if not body.submit:
        status = EntryStatus.draft
    elif body.kind == EntryKind.recollection.value:
        status = EntryStatus.submitted
    else:
        status = EntryStatus.approved  # DM-written canon / private notes publish directly
    e = JournalEntry(
        campaign_id=campaign_id, author_id=user.id, kind=body.kind, status=status.value, title=body.title,
        body=body.body, session_date=body.session_date,
    )
    db.add(e)
    _set_links(db, e, m, body.hex_ids, body.adventure_id)
    db.flush()
    audit(db, "journal.create", actor_id=user.id, campaign_id=campaign_id, target_type="journal", target_id=e.id,
          kind=e.kind, status=e.status)
    if e.kind == EntryKind.official.value and e.status == EntryStatus.approved.value:
        body = e.body.strip()
        body = body if len(body) <= 700 else body[:699].rstrip() + "…"
        discord_post(db, campaign_id, "recap_channel_id",
                     f"📜 **{e.title}**\n{body}\n{discord_url(f'/c/{campaign_id}/journal')}")
    db.commit()
    publish(campaign_id, "journal.updated", entry_id=e.id)
    return _out(db, e, m)


@router.patch("/journal/{entry_id}", response_model=EntryOut)
def update_entry(entry_id: uuid.UUID, body: EntryPatch, user: CurrentUser, db: DB) -> EntryOut:
    e, m = _load(db, entry_id, user)
    if not _can_edit(e, m):
        raise HTTPException(403, "You can't edit this entry")
    changes = body.model_dump(exclude_unset=True)
    hex_ids = changes.pop("hex_ids", None)
    adventure_id = changes.pop("adventure_id") if "adventure_id" in changes else _UNSET
    for k, v in changes.items():
        setattr(e, k, v)
    _set_links(db, e, m, hex_ids, adventure_id)
    if e.kind == EntryKind.recollection.value and e.status in (EntryStatus.approved, EntryStatus.rejected):
        # An edited note goes back for review, so canon only ever holds DM-approved text.
        e.status = EntryStatus.submitted.value
    audit(db, "journal.update", actor_id=user.id, campaign_id=e.campaign_id, target_type="journal",
          target_id=e.id, fields=sorted(changes) + (["hex_ids"] if hex_ids is not None else [])
          + (["adventure_id"] if adventure_id is not _UNSET else []))
    db.commit()
    publish(e.campaign_id, "journal.updated", entry_id=e.id)
    return _out(db, e, m)


@router.post("/journal/{entry_id}/submit", response_model=EntryOut)
def submit_entry(entry_id: uuid.UUID, user: CurrentUser, db: DB) -> EntryOut:
    e, m = _load(db, entry_id, user)
    if e.author_id != user.id or e.status != EntryStatus.draft.value:
        raise HTTPException(409, "Only your own drafts can be submitted")
    e.status = (
        EntryStatus.submitted.value if e.kind == EntryKind.recollection.value else EntryStatus.approved.value
    )
    audit(db, "journal.submit", actor_id=user.id, campaign_id=e.campaign_id, target_type="journal", target_id=e.id)
    db.commit()
    publish(e.campaign_id, "journal.updated", entry_id=e.id)
    return _out(db, e, m)


@router.post("/journal/{entry_id}/review", response_model=EntryOut)
def review_entry(entry_id: uuid.UUID, body: ReviewIn, user: CurrentUser, db: DB) -> EntryOut:
    e, m = _load(db, entry_id, user)
    require(m, Role.dm)
    if e.kind != EntryKind.recollection.value or e.status != EntryStatus.submitted.value:
        raise HTTPException(409, "Only submitted player notes can be reviewed")
    e.status = EntryStatus.approved.value if body.decision == "approve" else EntryStatus.rejected.value
    e.review_note = body.note
    e.reviewed_by_id, e.reviewed_at = user.id, utcnow()
    audit(db, f"journal.{body.decision}", actor_id=user.id, campaign_id=e.campaign_id, target_type="journal",
          target_id=e.id)
    db.commit()
    publish(e.campaign_id, "journal.updated", entry_id=e.id)
    return _out(db, e, m)


@router.delete("/journal/{entry_id}", status_code=204)
def delete_entry(entry_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    e, m = _load(db, entry_id, user)
    own_unpublished = e.author_id == user.id and e.status != EntryStatus.approved.value
    dm_entry = m.is_dm and e.kind != EntryKind.recollection.value
    if not (own_unpublished or dm_entry or m.is_admin):
        raise HTTPException(403, "You can't delete this entry")
    db.delete(e)
    audit(db, "journal.delete", actor_id=user.id, campaign_id=e.campaign_id, target_type="journal",
          target_id=e.id, title=e.title, kind=e.kind)
    db.commit()
    publish(e.campaign_id, "journal.updated", entry_id=e.id)
