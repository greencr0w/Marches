import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import and_, delete, func, or_, select, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, Membership, get_membership, require
from app.core.events import publish
from app.modules.campaigns.models import Role
from app.modules.characters.models import PUBLIC_STATUSES, Character
from app.modules.maps.models import HexCell, HexMap, Visibility
from app.modules.users.models import User
from app.modules.wiki import links as wl
from app.modules.wiki.knowledge import known_by, known_to_me, set_known, tell
from app.modules.wiki.models import PageVisibility, WikiLink, WikiPage, WikiPageKnowledge, WikiRevision
from app.modules.wiki.schemas import (
    EventOut,
    GraphOut,
    PageIn,
    PageOut,
    PagePatch,
    PageSummary,
    PageTypeT,
    Ref,
    RevisionOut,
    RevisionSummary,
)
from app.modules.worldcal import calendar as wc

router = APIRouter(tags=["wiki"])

# Fields a player can see: a change to any of them counts as news in catch-up views.
PLAYER_FIELDS = ("title", "page_type", "category", "attributes", "summary", "body", "parent_id", "hex_ids", "events")
SNAPSHOT_FIELDS = (*PLAYER_FIELDS, "dm_notes", "visibility")


def player_events(p: WikiPage) -> list[dict]:
    return [e for e in (p.events or []) if not e.get("dm_only")]


def _event_texts(p: WikiPage, dm: bool) -> str:
    return "\n".join(e.get("text", "") for e in (p.events or []) if dm or not e.get("dm_only"))


# ---------------------------------------------------------------- visibility (enforced here only)

def visible_filter(m: Membership):
    """Pages the caller may read. Drafts: their author only. DM pages: DMs and admins."""
    own_draft = and_(WikiPage.visibility == PageVisibility.draft.value, WikiPage.author_id == m.user.id)
    if m.is_dm:
        return or_(WikiPage.visibility != PageVisibility.draft.value, own_draft)
    known = and_(WikiPage.visibility == PageVisibility.known.value,
                 WikiPage.id.in_(known_to_me(WikiPageKnowledge, WikiPageKnowledge.page_id, m.user.id)))
    return or_(WikiPage.visibility == PageVisibility.players.value, own_draft, known)


def _visible_page_ids(db: Session, m: Membership, ids: set[uuid.UUID]) -> dict[uuid.UUID, WikiPage]:
    if not ids:
        return {}
    rows = db.scalars(
        select(WikiPage).where(WikiPage.id.in_(ids), WikiPage.campaign_id == m.campaign.id, visible_filter(m))
    )
    return {p.id: p for p in rows}


def _visible_characters(db: Session, m: Membership, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    q = select(Character.id, Character.name).where(Character.id.in_(ids), Character.campaign_id == m.campaign.id)
    if not m.is_dm:
        q = q.where(or_(Character.status.in_(PUBLIC_STATUSES), Character.owner_id == m.user.id))
    return dict(db.execute(q).all())


def _visible_hexes(db: Session, m: Membership, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    q = (
        select(HexCell.id, HexCell.q, HexCell.r, HexCell.label, HexMap.name)
        .join(HexMap, HexMap.id == HexCell.map_id)
        .where(HexCell.id.in_(ids), HexMap.campaign_id == m.campaign.id)
    )
    if not m.is_dm:
        q = q.where(HexCell.visibility == Visibility.revealed.value, HexMap.visible_to_players.is_(True))
    return {hid: (label or f"{mname} {q_},{r}") for hid, q_, r, label, mname in db.execute(q)}


def _load(db: Session, page_id: uuid.UUID, user: User) -> tuple[WikiPage, Membership]:
    p = db.get(WikiPage, page_id)
    if p is None:
        raise HTTPException(404, "Page not found")
    m = get_membership(db, p.campaign_id, user)
    if db.scalar(select(WikiPage.id).where(WikiPage.id == page_id, visible_filter(m))) is None:
        raise HTTPException(404, "Page not found")
    return p, m


# ---------------------------------------------------------------- output

def _summary(p: WikiPage) -> PageSummary:
    return PageSummary(
        id=p.id, title=p.title, page_type=p.page_type, category=p.category, summary=p.summary,
        visibility=p.visibility, parent_id=p.parent_id, updated_at=p.updated_at,
    )


def _hex_ids(db: Session, p: WikiPage) -> list[uuid.UUID]:
    return list(db.scalars(select(WikiLink.target_id).where(WikiLink.page_id == p.id, WikiLink.target_type == "hex")))


def _link_filter(m: Membership):
    """Links the caller may know about: links written only in DM notes are hidden from players."""
    return true() if m.is_dm else WikiLink.dm_only.is_(False)


def _out(db: Session, p: WikiPage, m: Membership) -> PageOut:
    token_ids = (
        wl.stored_ids(p.body) | wl.stored_ids(_event_texts(p, m.is_dm))
        | (wl.stored_ids(p.dm_notes) if m.is_dm else set())
    )
    pages = _visible_page_ids(db, m, {i for t, i in token_ids if t == "page"})
    chars = _visible_characters(db, m, {i for t, i in token_ids if t == "character"})
    hexes = _visible_hexes(db, m, set(_hex_ids(db, p)))
    refs = (
        [Ref(type="page", id=i, name=x.title) for i, x in pages.items()]
        + [Ref(type="character", id=i, name=n) for i, n in chars.items()]
        + [Ref(type="hex", id=i, name=n) for i, n in hexes.items()]
    )
    names = {("page", i): x.title for i, x in pages.items()} | {("character", i): n for i, n in chars.items()}

    back_ids = select(WikiLink.page_id).where(
        WikiLink.target_type == "page", WikiLink.target_id == p.id, _link_filter(m)
    )
    backlinks = db.scalars(
        select(WikiPage).where(WikiPage.id.in_(back_ids), visible_filter(m)).order_by(WikiPage.title)
    )
    parent_visible = p.parent_id is None or bool(_visible_page_ids(db, m, {p.parent_id}))
    children = db.scalars(
        select(WikiPage).where(WikiPage.parent_id == p.id, visible_filter(m)).order_by(WikiPage.title)
    )
    users = {
        u.id: u.display_name
        for u in db.scalars(select(User).where(User.id.in_({x for x in (p.author_id, p.updated_by_id) if x})))
    }
    summary = _summary(p)
    if not parent_visible:
        summary.parent_id = None
    return PageOut(
        **summary.model_dump(), campaign_id=p.campaign_id, attributes=p.attributes or {}, body=p.body,
        edit_body=wl.to_edit(p.body, names) if m.is_dm else None,
        dm_notes=p.dm_notes if m.is_dm else None,
        edit_dm_notes=wl.to_edit(p.dm_notes, names) if m.is_dm else None,
        hex_ids=sorted(hexes, key=str),
        events=[
            EventOut(id=e["id"], date=e.get("date", ""), day=e.get("day"),
                     day_label=wc.label(m.campaign.world_calendar, e.get("day")),
                     title=e.get("title", ""), text=e.get("text", ""),
                     edit_text=wl.to_edit(e.get("text", ""), names) if m.is_dm else None,
                     dm_only=bool(e.get("dm_only")))
            for e in (p.events or []) if m.is_dm or not e.get("dm_only")
        ],
        refs=refs, backlinks=[_summary(b) for b in backlinks],
        children=[_summary(c) for c in children], revision=p.revision,
        author_name=users.get(p.author_id), updated_by_name=users.get(p.updated_by_id), created_at=p.created_at,
        unresolved=_unresolved(p) if m.is_dm else [], can_edit=m.is_dm,
        **_known_out(db, p, m),
    )


def _known_out(db: Session, p: WikiPage, m: Membership) -> dict:
    chars = known_by(db, WikiPageKnowledge, WikiPageKnowledge.page_id, [p.id])[p.id]
    if not m.is_dm:
        chars = [c for c in chars if c.owner_id == m.user.id]
    return {"known_by": [c.id for c in chars], "known_by_names": [c.name for c in chars]}


def _unresolved(p: WikiPage) -> list[str]:
    out = wl.unresolved_titles(p.body)
    for text in (p.dm_notes, _event_texts(p, True)):
        out += [t for t in wl.unresolved_titles(text) if t not in out]
    return out


# ---------------------------------------------------------------- writing

def _check_parent(db: Session, m: Membership, page: WikiPage | None, parent_id: uuid.UUID | None) -> None:
    if parent_id is None:
        return
    if not _visible_page_ids(db, m, {parent_id}):
        raise HTTPException(422, "Parent page not found")
    # No cycles: walk up from the new parent and make sure we never meet this page.
    seen, cur = set(), parent_id
    while cur is not None and page is not None:
        if cur == page.id:
            raise HTTPException(422, "A page can't be inside itself")
        if cur in seen:
            break
        seen.add(cur)
        cur = db.scalar(select(WikiPage.parent_id).where(WikiPage.id == cur))


def _apply_links(db: Session, m: Membership, p: WikiPage, hex_ids: list[uuid.UUID] | None) -> None:
    """Store the body and DM notes with id links, and rebuild the page's outgoing links."""
    cid = m.campaign.id

    def page_by_title(t: str) -> uuid.UUID | None:
        return db.scalar(
            select(WikiPage.id).where(
                WikiPage.campaign_id == cid, func.lower(WikiPage.title) == t.lower(), visible_filter(m)
            )
        )

    def char_by_name(n: str) -> uuid.UUID | None:
        ids = list(db.scalars(
            select(Character.id).where(Character.campaign_id == cid, func.lower(Character.name) == n.lower()).limit(2)
        ))
        return ids[0] if len(ids) == 1 else None

    def known(kind: str, i: uuid.UUID) -> bool:
        model = WikiPage if kind == "page" else Character
        return db.scalar(select(model.id).where(model.id == i, model.campaign_id == cid)) is not None

    p.body, targets, _ = wl.to_storage(p.body, page_by_title, char_by_name, known)
    p.dm_notes, note_targets, _ = wl.to_storage(p.dm_notes, page_by_title, char_by_name, known)
    if p.events:
        events = []
        for e in p.events:
            text, ev_targets, _ = wl.to_storage(e.get("text", ""), page_by_title, char_by_name, known)
            (note_targets if e.get("dm_only") else targets).update(ev_targets)
            events.append({**e, "text": text})
        p.events = events
    targets.discard(("page", p.id))
    note_targets.discard(("page", p.id))
    if hex_ids is None:
        hexes = set(_hex_ids(db, p)) if p.id else set()
    else:
        hexes = set(hex_ids)
        if set(_visible_hexes(db, m, hexes)) != hexes:
            raise HTTPException(422, "One or more linked hexes don't exist or aren't visible to you")
    db.flush()
    db.execute(delete(WikiLink).where(WikiLink.page_id == p.id))
    for kind, i in sorted(targets | {("hex", h) for h in hexes}, key=str):
        db.add(WikiLink(page_id=p.id, target_type=kind, target_id=i))
    for kind, i in sorted(note_targets - targets, key=str):
        db.add(WikiLink(page_id=p.id, target_type=kind, target_id=i, dm_only=True))


def _clean_events(events: list[dict]) -> list[dict]:
    """Events as stored: every one with an id (kept across edits, so links to them stay put)."""
    out, seen = [], set()
    for e in events:
        eid = str(e.get("id") or uuid.uuid4())
        if eid in seen:
            eid = str(uuid.uuid4())
        seen.add(eid)
        out.append({"id": eid, "date": e.get("date", ""), "day": e.get("day"), "title": e.get("title", ""),
                    "text": e.get("text", ""),
                    "dm_only": bool(e.get("dm_only"))})
    return out


def _snapshot(db: Session, p: WikiPage) -> dict:
    data = {f: getattr(p, f) for f in SNAPSHOT_FIELDS if f != "hex_ids"}
    data["hex_ids"] = sorted(str(h) for h in _hex_ids(db, p))
    data["parent_id"] = str(p.parent_id) if p.parent_id else None
    return data


def _record(db: Session, p: WikiPage, user: User, note: str) -> None:
    db.flush()
    db.add(WikiRevision(page_id=p.id, number=p.revision, author_id=user.id, note=note, snapshot=_snapshot(db, p)))


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if "uq_wiki_pages_campaign_title" in str(exc):
            raise HTTPException(409, "Another page already has that title") from None
        raise


def _player_view(p: WikiPage, hex_ids: list) -> tuple | None:
    if p.visibility not in (PageVisibility.players.value, PageVisibility.known.value):
        return None
    fields = tuple(str(getattr(p, f)) for f in PLAYER_FIELDS if f not in ("hex_ids", "events"))
    return fields + (tuple(sorted(map(str, hex_ids))), str(player_events(p)))


def _save(db: Session, m: Membership, p: WikiPage, changes: dict, user: User, note: str, creating: bool) -> None:
    before = None if creating else _player_view(p, _hex_ids(db, p))
    hex_ids = changes.pop("hex_ids", None)
    known = changes.pop("known_by", None)
    if "events" in changes:
        changes["events"] = _clean_events(changes["events"] or [])
    if "parent_id" in changes:
        _check_parent(db, m, None if creating else p, changes["parent_id"])
    if "title" in changes and not creating:
        clash = db.scalar(select(WikiPage.id).where(
            WikiPage.campaign_id == p.campaign_id, func.lower(WikiPage.title) == changes["title"].lower(),
            WikiPage.id != p.id,
        ))
        if clash:
            raise HTTPException(409, "Another page already has that title")
    for k, v in changes.items():
        setattr(p, k, v)
    if creating:
        db.add(p)
        db.flush()
    p.updated_by_id = user.id
    _apply_links(db, m, p, hex_ids)
    if known is not None:
        added = set_known(db, WikiPageKnowledge, "page_id", p.id, p.campaign_id, known)
        if p.visibility == PageVisibility.known.value and added:
            tell(db, p.campaign_id, added, p.title, f"/c/{p.campaign_id}/wiki/{p.id}")
    db.flush()
    after = _player_view(p, _hex_ids(db, p))
    if after is not None and after != before:
        p.player_updated_at = utcnow()


def _relink_wanted(db: Session, m: Membership, new: WikiPage) -> None:
    """Pages that already wrote [[New title]] now link to the new page (no new revision: the text
    reads the same, the link just starts working)."""
    pattern = "%[[" + new.title.replace("%", "").replace("_", "\\_") + "%"
    for other in db.scalars(select(WikiPage).where(
        WikiPage.campaign_id == new.campaign_id, WikiPage.id != new.id,
        or_(WikiPage.body.ilike(pattern), WikiPage.dm_notes.ilike(pattern)),
    )):
        if any(t.lower() == new.title.lower() for t in _unresolved(other)):
            _apply_links(db, m, other, None)


@router.get("/campaigns/{campaign_id}/wiki", response_model=list[PageSummary])
def list_pages(
    campaign_id: uuid.UUID, user: CurrentUser, db: DB, q: str | None = None, page_type: PageTypeT | None = None,
    category: str | None = None, parent_id: uuid.UUID | None = None, links_to: str | None = None,
    limit: int = 200, offset: int = 0,
) -> list[PageSummary]:
    """All pages the caller can read. q searches titles and text (DMs also search DM notes).
    links_to=page:<id> | character:<id> | hex:<id> lists the pages that link there."""
    m = get_membership(db, campaign_id, user)
    stmt = select(WikiPage).where(WikiPage.campaign_id == campaign_id, visible_filter(m))
    if page_type:
        stmt = stmt.where(WikiPage.page_type == page_type)
    if category is not None:
        stmt = stmt.where(WikiPage.category == category)
    if parent_id:
        stmt = stmt.where(WikiPage.parent_id == parent_id)
    if links_to:
        kind, _, raw = links_to.partition(":")
        try:
            target = uuid.UUID(raw)
        except ValueError:
            raise HTTPException(422, "links_to must look like page:<id>, character:<id> or hex:<id>") from None
        if kind not in ("page", "character", "hex"):
            raise HTTPException(422, "links_to must look like page:<id>, character:<id> or hex:<id>")
        stmt = stmt.where(WikiPage.id.in_(
            select(WikiLink.page_id).where(
                WikiLink.target_type == kind, WikiLink.target_id == target, _link_filter(m)
            )
        ))
    order = [WikiPage.title]
    if q and q.strip():
        q = q.strip()[:200]
        text_parts = [WikiPage.title, WikiPage.summary, WikiPage.category, WikiPage.body]
        if m.is_dm:
            text_parts.append(WikiPage.dm_notes)
        doc = func.to_tsvector("simple", func.concat_ws(" ", *text_parts))
        query = func.websearch_to_tsquery("simple", q)
        like = f"%{q.replace('%', '').replace('_', '')}%"
        stmt = stmt.where(or_(doc.op("@@")(query), WikiPage.title.ilike(like), WikiPage.summary.ilike(like)))
        order = [WikiPage.title.ilike(like).desc(), func.ts_rank(doc, query).desc(), WikiPage.title]
    stmt = stmt.order_by(*order).limit(min(max(limit, 1), 500)).offset(max(offset, 0))
    return [_summary(p) for p in db.scalars(stmt)]


@router.get("/campaigns/{campaign_id}/wiki/categories", response_model=list[str])
def list_categories(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> list[str]:
    m = get_membership(db, campaign_id, user)
    return list(db.scalars(
        select(WikiPage.category).where(WikiPage.campaign_id == campaign_id, WikiPage.category != "", visible_filter(m))
        .distinct().order_by(WikiPage.category)
    ))


@router.get("/campaigns/{campaign_id}/wiki/graph", response_model=GraphOut)
def graph(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> GraphOut:
    """Pages and the links between them, both ends visible to the caller."""
    m = get_membership(db, campaign_id, user)
    pages = {p.id: p for p in db.scalars(
        select(WikiPage).where(WikiPage.campaign_id == campaign_id, visible_filter(m)).order_by(WikiPage.title)
    )}
    edges = db.execute(
        select(WikiLink.page_id, WikiLink.target_id).where(
            WikiLink.page_id.in_(pages), WikiLink.target_type == "page", WikiLink.target_id.in_(pages),
            _link_filter(m),
        ).distinct()
    ).all()
    return GraphOut(nodes=[_summary(p) for p in pages.values()], edges=[(a, b) for a, b in edges])


@router.get("/wiki/{page_id}", response_model=PageOut)
def get_page(page_id: uuid.UUID, user: CurrentUser, db: DB) -> PageOut:
    p, m = _load(db, page_id, user)
    return _out(db, p, m)


@router.post("/campaigns/{campaign_id}/wiki", response_model=PageOut, status_code=201)
def create_page(campaign_id: uuid.UUID, body: PageIn, user: CurrentUser, db: DB) -> PageOut:
    m = get_membership(db, campaign_id, user)
    require(m, Role.dm)
    if db.scalar(select(WikiPage.id).where(
        WikiPage.campaign_id == campaign_id, func.lower(WikiPage.title) == body.title.lower()
    )):
        raise HTTPException(409, "Another page already has that title")
    p = WikiPage(campaign_id=campaign_id, author_id=user.id, revision=1)
    _save(db, m, p, body.model_dump(), user, "", creating=True)
    _record(db, p, user, "Created")
    _relink_wanted(db, m, p)
    audit(db, "wiki.create", actor_id=user.id, campaign_id=campaign_id, target_type="wiki", target_id=p.id,
          title=p.title, visibility=p.visibility)
    _commit(db)
    publish(campaign_id, "wiki.updated", page_id=p.id)
    return _out(db, p, m)


@router.patch("/wiki/{page_id}", response_model=PageOut)
def update_page(page_id: uuid.UUID, body: PagePatch, user: CurrentUser, db: DB) -> PageOut:
    p, m = _load(db, page_id, user)
    require(m, Role.dm)
    if body.base_revision is not None and body.base_revision != p.revision:
        raise HTTPException(409, f"Someone else saved this page while you were editing (now revision {p.revision})")
    changes = body.model_dump(exclude_unset=True, exclude={"base_revision", "note"})
    if not changes:
        return _out(db, p, m)
    old_title = p.title
    _save(db, m, p, changes, user, body.note, creating=False)
    p.revision += 1
    _record(db, p, user, body.note)
    audit(db, "wiki.update", actor_id=user.id, campaign_id=p.campaign_id, target_type="wiki", target_id=p.id,
          fields=sorted(changes), **({"renamed_from": old_title} if old_title != p.title else {}))
    _commit(db)
    publish(p.campaign_id, "wiki.updated", page_id=p.id)
    return _out(db, p, m)


@router.delete("/wiki/{page_id}", status_code=204)
def delete_page(page_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    p, m = _load(db, page_id, user)
    require(m, Role.dm)
    db.delete(p)
    audit(db, "wiki.delete", actor_id=user.id, campaign_id=p.campaign_id, target_type="wiki", target_id=p.id,
          title=p.title)
    db.commit()
    publish(p.campaign_id, "wiki.updated", page_id=p.id)


# ---------------------------------------------------------------- history (DMs only: old revisions can
# hold text from when a page was DM-only or a draft)

@router.get("/wiki/{page_id}/revisions", response_model=list[RevisionSummary])
def list_revisions(page_id: uuid.UUID, user: CurrentUser, db: DB) -> list[RevisionSummary]:
    p, m = _load(db, page_id, user)
    require(m, Role.dm)
    revs = list(db.scalars(select(WikiRevision).where(WikiRevision.page_id == p.id).order_by(WikiRevision.number.desc())))
    names = _names(db, {r.author_id for r in revs if r.author_id})
    return [RevisionSummary(number=r.number, author_name=names.get(r.author_id), created_at=r.created_at, note=r.note,
                            title=r.snapshot.get("title", "")) for r in revs]


def _names(db: Session, ids: set) -> dict:
    return {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


def _revision(db: Session, p: WikiPage, number: int) -> WikiRevision:
    r = db.scalar(select(WikiRevision).where(WikiRevision.page_id == p.id, WikiRevision.number == number))
    if r is None:
        raise HTTPException(404, "Revision not found")
    return r


@router.get("/wiki/{page_id}/revisions/{number}", response_model=RevisionOut)
def get_revision(page_id: uuid.UUID, number: int, user: CurrentUser, db: DB) -> RevisionOut:
    p, m = _load(db, page_id, user)
    require(m, Role.dm)
    r = _revision(db, p, number)
    snap = dict(r.snapshot)
    # Show links with today's names, the way the editor would.
    ids = wl.stored_ids(snap.get("body", "")) | wl.stored_ids(snap.get("dm_notes", ""))
    names = {("page", i): x.title for i, x in _visible_page_ids(db, m, {i for t, i in ids if t == "page"}).items()}
    names |= {("character", i): n for i, n in _visible_characters(db, m, {i for t, i in ids if t == "character"}).items()}
    snap["body"] = wl.to_edit(snap.get("body", ""), names)
    snap["dm_notes"] = wl.to_edit(snap.get("dm_notes", ""), names)
    author = _names(db, {r.author_id} if r.author_id else set()).get(r.author_id)
    return RevisionOut(number=r.number, author_name=author, created_at=r.created_at, note=r.note,
                       title=snap.get("title", ""), snapshot=snap)


@router.post("/wiki/{page_id}/revisions/{number}/restore", response_model=PageOut)
def restore_revision(page_id: uuid.UUID, number: int, user: CurrentUser, db: DB) -> PageOut:
    p, m = _load(db, page_id, user)
    require(m, Role.dm)
    snap = _revision(db, p, number).snapshot
    changes = {f: snap[f] for f in SNAPSHOT_FIELDS if f in snap}
    if changes.get("parent_id"):
        pid = uuid.UUID(changes["parent_id"])
        changes["parent_id"] = pid if _visible_page_ids(db, m, {pid}) else None
    # Hexes that have since gone (or that this DM can't see) are dropped rather than failing the restore.
    wanted = {uuid.UUID(h) for h in changes.get("hex_ids", [])}
    changes["hex_ids"] = list(_visible_hexes(db, m, wanted))
    _save(db, m, p, changes, user, "", creating=False)
    p.revision += 1
    _record(db, p, user, f"Restored revision {number}")
    audit(db, "wiki.restore", actor_id=user.id, campaign_id=p.campaign_id, target_type="wiki", target_id=p.id,
          revision=number)
    _commit(db)
    publish(p.campaign_id, "wiki.updated", page_id=p.id)
    return _out(db, p, m)

