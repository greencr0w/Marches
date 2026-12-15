"""Hub towns, their DMs, and the quests and rumours that gate adventures.

Players see only discovered hubs and known leads. A hub's DMs (or, while it has none, any DM)
manage it and its leads; campaign admins can do everything, including choosing the hub's DMs.
"""

import uuid

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, Membership, get_membership, require
from app.core.events import publish
from app.modules.adventures.models import Adventure, AdventureStatus
from app.modules.adventures.service import publish_due
from app.modules.campaigns.models import CampaignMember, Role
from app.modules.hubs.gating import announce_unlocked, visible_ids
from app.modules.hubs.models import Hub, HubDM, Lead, LeadKind, QuestStatus
from app.modules.hubs.schemas import (
    DiscoveryIn,
    HubDMOut,
    HubDMsIn,
    HubIn,
    HubOut,
    HubPage,
    HubPatch,
    LeadIn,
    LeadOut,
    LeadPatch,
)
from app.modules.maps.models import HexCell, HexMap
from app.modules.media.models import MediaFile
from app.modules.notifications.service import flush_events
from app.modules.users.models import User
from app.modules.wiki.models import WikiLink, WikiPage

router = APIRouter(tags=["hubs"])


# ---- permissions -------------------------------------------------------------


def _hub_dm_ids(db: Session, hub_ids: set[uuid.UUID]) -> dict[uuid.UUID, list[uuid.UUID]]:
    out: dict[uuid.UUID, list[uuid.UUID]] = {h: [] for h in hub_ids}
    if hub_ids:
        for hid, uid in db.execute(select(HubDM.hub_id, HubDM.user_id).where(HubDM.hub_id.in_(hub_ids))
                                   .order_by(HubDM.created_at)):
            out[hid].append(uid)
    return out


def _can_manage_hub(m: Membership, dm_ids: list[uuid.UUID]) -> bool:
    """Admins always; otherwise the hub's own DMs, or any DM while the hub has none."""
    if m.is_admin:
        return True
    return m.is_dm and (not dm_ids or m.user.id in dm_ids)


def _load_hub(db: Session, hub_id: uuid.UUID, user: User) -> tuple[Hub, Membership]:
    hub = db.get(Hub, hub_id)
    if hub is None:
        raise HTTPException(404, "Hub not found")
    m = get_membership(db, hub.campaign_id, user)
    if hub.discovered_at is None and not m.is_dm:
        raise HTTPException(404, "Hub not found")
    return hub, m


def _manage_hub(db: Session, hub_id: uuid.UUID, user: User) -> tuple[Hub, Membership]:
    hub, m = _load_hub(db, hub_id, user)
    if not _can_manage_hub(m, _hub_dm_ids(db, {hub.id})[hub.id]):
        raise HTTPException(403, "Only this hub's DMs or a campaign admin can do that")
    return hub, m


def _check_hex(db: Session, campaign_id: uuid.UUID, hex_id: uuid.UUID | None) -> None:
    if hex_id is not None and db.scalar(
        select(HexCell.id).join(HexMap, HexMap.id == HexCell.map_id)
        .where(HexCell.id == hex_id, HexMap.campaign_id == campaign_id)
    ) is None:
        raise HTTPException(422, "Unknown hex")


def _check_image(db: Session, campaign_id: uuid.UUID, image_id: uuid.UUID | None) -> None:
    if image_id is not None:
        mf = db.get(MediaFile, image_id)
        if mf is None or mf.campaign_id != campaign_id:
            raise HTTPException(422, "Unknown image")


def _check_wiki(db: Session, campaign_id: uuid.UUID, page_id: uuid.UUID | None) -> None:
    if page_id is not None and db.scalar(
        select(WikiPage.id).where(WikiPage.id == page_id, WikiPage.campaign_id == campaign_id)
    ) is None:
        raise HTTPException(422, "Unknown wiki page")


def _readable_pages(db: Session, m: Membership, ids: set[uuid.UUID]) -> dict[uuid.UUID, WikiPage]:
    from app.modules.wiki.router import visible_filter

    if not ids:
        return {}
    return {p.id: p for p in db.scalars(select(WikiPage).where(
        WikiPage.id.in_(ids), WikiPage.campaign_id == m.campaign.id, visible_filter(m)))}


def _set_dms(db: Session, hub: Hub, user_ids: list[uuid.UUID]) -> None:
    wanted = list(dict.fromkeys(user_ids))
    if wanted:
        roles = dict(db.execute(select(CampaignMember.user_id, CampaignMember.role).where(
            CampaignMember.campaign_id == hub.campaign_id, CampaignMember.user_id.in_(wanted))).all())
        if any(roles.get(u) not in (Role.dm.value, Role.admin.value) for u in wanted):
            raise HTTPException(422, "Hub DMs must be DMs in this campaign")
    current = {d.user_id: d for d in db.scalars(select(HubDM).where(HubDM.hub_id == hub.id))}
    for uid, row in current.items():
        if uid not in wanted:
            db.delete(row)
    for uid in wanted:
        if uid not in current:
            db.add(HubDM(hub_id=hub.id, user_id=uid))


# ---- output ------------------------------------------------------------------


def _hub_out(db: Session, m: Membership, hubs: list[Hub]) -> list[HubOut]:
    ids = {h.id for h in hubs}
    dm_ids = _hub_dm_ids(db, ids)
    names = {u.id: u.display_name for u in db.scalars(
        select(User).where(User.id.in_({u for v in dm_ids.values() for u in v})))} if ids else {}
    hex_ids = {h.hex_id for h in hubs if h.hex_id}
    hexes = {c.id: c for c in db.scalars(select(HexCell).where(HexCell.id.in_(hex_ids)))} if hex_ids else {}
    advs = list(db.scalars(select(Adventure).where(
        Adventure.hub_id.in_(ids), Adventure.status == AdventureStatus.open.value))) if ids else []
    seen = visible_ids(db, advs, m.user.id, m.is_dm)
    open_n: dict[uuid.UUID, int] = {}
    for a in advs:
        if a.id in seen:
            open_n[a.hub_id] = open_n.get(a.hub_id, 0) + 1
    lead_q = select(Lead.hub_id, func.count()).where(Lead.hub_id.in_(ids), Lead.known_at.is_not(None)) \
        .group_by(Lead.hub_id)
    leads_n = dict(db.execute(lead_q).all()) if ids else {}
    pages = _readable_pages(db, m, {h.wiki_page_id for h in hubs if h.wiki_page_id})
    out = []
    for h in hubs:
        cell = hexes.get(h.hex_id) if h.hex_id else None
        # Players only learn where a hub is if that hex is on their map.
        show_hex = cell is not None and (m.is_dm or cell.visibility == "revealed")
        manage = _can_manage_hub(m, dm_ids[h.id])
        out.append(HubOut(
            id=h.id, campaign_id=h.campaign_id, name=h.name, summary=h.summary, image_id=h.image_id,
            hex_id=h.hex_id if show_hex else None,
            hex_label=(cell.label or f"{cell.q},{cell.r}") if show_hex else None,
            map_id=cell.map_id if show_hex else None,
            discovered=h.discovered_at is not None, discovered_at=h.discovered_at,
            dms=[HubDMOut(user_id=u, name=names.get(u, "?")) for u in dm_ids[h.id]],
            open_adventures=open_n.get(h.id, 0), known_leads=leads_n.get(h.id, 0),
            wiki_page_id=h.wiki_page_id if h.wiki_page_id in pages else None,
            wiki_page_title=pages[h.wiki_page_id].title if h.wiki_page_id in pages else None,
            dm_notes=h.dm_notes if m.is_dm else "", discover_with_hex=h.discover_with_hex,
            can_manage=manage,
        ))
    return out


def _changed(db: Session, campaign_id: uuid.UUID) -> None:
    """Commit, then announce any adventures this change unlocked for players."""
    db.flush()
    announce_unlocked(db, campaign_id)
    db.commit()
    flush_events(db)
    publish(campaign_id, "hubs.updated")
    publish(campaign_id, "adventures.updated")


def _refuse_if_gating(db: Session, campaign_id: uuid.UUID, target: uuid.UUID, *, at_hub: bool) -> None:
    """Deleting a gate would silently show its upcoming adventures to players, so make the DM choose."""
    sid = str(target)
    titles = [a.title for a in db.scalars(select(Adventure).where(
        Adventure.campaign_id == campaign_id,
        Adventure.status.in_((AdventureStatus.draft.value, AdventureStatus.open.value)),
    )) if (at_hub and a.hub_id == target) or any(p.get("id") == sid for p in (a.prerequisites or []))]
    if titles:
        raise HTTPException(409, "Upcoming adventures depend on this: " + ", ".join(titles[:5])
                            + ". Change or cancel them first.")


# ---- hubs --------------------------------------------------------------------


@router.get("/campaigns/{campaign_id}/hubs", response_model=list[HubOut])
def list_hubs(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> list[HubOut]:
    m = get_membership(db, campaign_id, user)
    publish_due(db, campaign_id)  # also discovers hubs whose hex was revealed
    stmt = select(Hub).where(Hub.campaign_id == campaign_id).order_by(Hub.name)
    if not m.is_dm:
        stmt = stmt.where(Hub.discovered_at.is_not(None))
    return _hub_out(db, m, list(db.scalars(stmt)))


@router.get("/hubs/{hub_id}", response_model=HubOut)
def get_hub(hub_id: uuid.UUID, user: CurrentUser, db: DB) -> HubOut:
    hub = db.get(Hub, hub_id)
    if hub is not None:
        publish_due(db, hub.campaign_id)
    hub, m = _load_hub(db, hub_id, user)
    return _hub_out(db, m, [hub])[0]


@router.get("/hubs/{hub_id}/pages", response_model=list[HubPage])
def hub_pages(hub_id: uuid.UUID, user: CurrentUser, db: DB) -> list[HubPage]:
    """Wiki pages for this hub: its own page, the pages that page links to (NPCs, factions...),
    and pages that link to the hub's page or its hex. Only pages and links the viewer may read."""
    hub, m = _load_hub(db, hub_id, user)
    link_ok = WikiLink.dm_only.is_(False) if not m.is_dm else WikiLink.id.is_not(None)
    found: dict[uuid.UUID, str] = {}
    if hub.wiki_page_id:
        found[hub.wiki_page_id] = "hub"
        for (tid,) in db.execute(select(WikiLink.target_id).where(
            WikiLink.page_id == hub.wiki_page_id, WikiLink.target_type == "page", link_ok)):
            found.setdefault(tid, "links_from_hub")
        for (pid,) in db.execute(select(WikiLink.page_id).where(
            WikiLink.target_type == "page", WikiLink.target_id == hub.wiki_page_id, link_ok)):
            found.setdefault(pid, "about_hub")
    hex_visible = hub.hex_id is not None and (m.is_dm or db.scalar(
        select(HexCell.visibility).where(HexCell.id == hub.hex_id)) == "revealed")
    hex_pages: set[uuid.UUID] = set()
    if hex_visible:
        hex_pages = set(db.scalars(select(WikiLink.page_id).where(
            WikiLink.target_type == "hex", WikiLink.target_id == hub.hex_id, link_ok)))
        for pid in hex_pages:
            found.setdefault(pid, "about_hex")
    pages = _readable_pages(db, m, set(found))
    if hub.wiki_page_id not in pages:
        # A hub page the viewer can't read also hides everything known only through it.
        found = {k: "about_hex" for k in hex_pages if k != hub.wiki_page_id}
    order = {"hub": 0, "links_from_hub": 1, "about_hub": 2, "about_hex": 3}
    rows = sorted((p for p in pages.values() if p.id in found),
                  key=lambda p: (order[found[p.id]], p.page_type, p.title.lower()))
    return [HubPage(id=p.id, title=p.title, page_type=p.page_type, summary=p.summary, relation=found[p.id])
            for p in rows]


@router.post("/campaigns/{campaign_id}/hubs", response_model=HubOut, status_code=201)
def create_hub(campaign_id: uuid.UUID, body: HubIn, user: CurrentUser, db: DB) -> HubOut:
    m = get_membership(db, campaign_id, user)
    require(m, Role.dm)
    _check_hex(db, campaign_id, body.hex_id)
    _check_image(db, campaign_id, body.image_id)
    _check_wiki(db, campaign_id, body.wiki_page_id)
    hub = Hub(campaign_id=campaign_id, name=body.name, summary=body.summary, dm_notes=body.dm_notes,
              hex_id=body.hex_id, image_id=body.image_id, discover_with_hex=body.discover_with_hex,
              wiki_page_id=body.wiki_page_id)
    if body.discovered:
        hub.discovered_at, hub.discovered_by_id = utcnow(), user.id
    db.add(hub)
    db.flush()
    dms = [user.id]
    if body.dm_ids is not None and body.dm_ids != [user.id]:
        require(m, Role.admin)
        dms = body.dm_ids
    _set_dms(db, hub, dms)
    audit(db, "hub.create", actor_id=user.id, campaign_id=campaign_id, target_type="hub", target_id=hub.id,
          name=hub.name)
    _changed(db, campaign_id)
    return _hub_out(db, m, [hub])[0]


@router.patch("/hubs/{hub_id}", response_model=HubOut)
def update_hub(hub_id: uuid.UUID, body: HubPatch, user: CurrentUser, db: DB) -> HubOut:
    hub, m = _manage_hub(db, hub_id, user)
    changes = body.model_dump(exclude_unset=True)
    if "hex_id" in changes:
        _check_hex(db, hub.campaign_id, changes["hex_id"])
    if "image_id" in changes:
        _check_image(db, hub.campaign_id, changes["image_id"])
    if "wiki_page_id" in changes:
        _check_wiki(db, hub.campaign_id, changes["wiki_page_id"])
    for k in ("name", "summary", "dm_notes", "discover_with_hex"):
        if changes.get(k) is None:
            changes.pop(k, None)
    for k, v in changes.items():
        setattr(hub, k, v)
    audit(db, "hub.update", actor_id=user.id, campaign_id=hub.campaign_id, target_type="hub", target_id=hub.id,
          fields=sorted(changes))
    _changed(db, hub.campaign_id)
    return _hub_out(db, m, [hub])[0]


@router.put("/hubs/{hub_id}/dms", response_model=HubOut)
def set_hub_dms(hub_id: uuid.UUID, body: HubDMsIn, user: CurrentUser, db: DB) -> HubOut:
    hub, m = _load_hub(db, hub_id, user)
    require(m, Role.admin)
    _set_dms(db, hub, body.user_ids)
    audit(db, "hub.dms", actor_id=user.id, campaign_id=hub.campaign_id, target_type="hub", target_id=hub.id,
          dms=[str(u) for u in body.user_ids])
    _changed(db, hub.campaign_id)
    return _hub_out(db, m, [hub])[0]


@router.post("/hubs/{hub_id}/discovery", response_model=HubOut)
def set_discovery(hub_id: uuid.UUID, body: DiscoveryIn, user: CurrentUser, db: DB) -> HubOut:
    """Mark a hub found (players see it and its adventures) or hide it again."""
    hub, m = _manage_hub(db, hub_id, user)
    if body.discovered and hub.discovered_at is None:
        hub.discovered_at, hub.discovered_by_id = utcnow(), user.id
    elif not body.discovered:
        hub.discovered_at, hub.discovered_by_id = None, None
        hub.discover_with_hex = False  # else revealing its hex would undo this straight away
    audit(db, "hub.discovery", actor_id=user.id, campaign_id=hub.campaign_id, target_type="hub",
          target_id=hub.id, discovered=body.discovered)
    _changed(db, hub.campaign_id)
    return _hub_out(db, m, [hub])[0]


@router.delete("/hubs/{hub_id}", status_code=204)
def delete_hub(hub_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    """Refused while upcoming adventures depend on it; finished ones and leads keep, without a hub."""
    hub, _ = _manage_hub(db, hub_id, user)
    campaign_id = hub.campaign_id
    audit(db, "hub.delete", actor_id=user.id, campaign_id=campaign_id, target_type="hub", target_id=hub.id,
          name=hub.name)
    _refuse_if_gating(db, campaign_id, hub.id, at_hub=True)
    db.delete(hub)
    _changed(db, campaign_id)
    return Response(status_code=204)


# ---- quests and rumours ------------------------------------------------------


def _can_manage_lead(db: Session, m: Membership, lead_hub_id: uuid.UUID | None) -> bool:
    if lead_hub_id is None:
        return m.is_dm
    return _can_manage_hub(m, _hub_dm_ids(db, {lead_hub_id})[lead_hub_id])


def _lead_out(db: Session, m: Membership, leads: list[Lead]) -> list[LeadOut]:
    hub_ids = {x.hub_id for x in leads if x.hub_id}
    hubs = {h.id: h for h in db.scalars(select(Hub).where(Hub.id.in_(hub_ids)))} if hub_ids else {}
    dm_ids = _hub_dm_ids(db, hub_ids)
    out = []
    for x in leads:
        hub = hubs.get(x.hub_id) if x.hub_id else None
        # Players don't learn the name of a hub they haven't found from a rumour about it.
        hub_known = hub is not None and (m.is_dm or hub.discovered_at is not None)
        manage = m.is_admin or (m.is_dm and (x.hub_id is None or _can_manage_hub(m, dm_ids.get(x.hub_id, []))))
        out.append(LeadOut(
            id=x.id, campaign_id=x.campaign_id, hub_id=x.hub_id if hub_known else None,
            hub_name=hub.name if hub_known else None, kind=x.kind, title=x.title, body=x.body,
            status=x.status, known=x.known_at is not None, known_at=x.known_at,
            dm_notes=x.dm_notes if m.is_dm else "", can_manage=manage,
        ))
    return out


def _check_lead_hub(db: Session, m: Membership, hub_id: uuid.UUID | None) -> None:
    if hub_id is None:
        return
    hub = db.get(Hub, hub_id)
    if hub is None or hub.campaign_id != m.campaign.id:
        raise HTTPException(422, "Unknown hub")
    if not _can_manage_lead(db, m, hub_id):
        raise HTTPException(403, "Only this hub's DMs or a campaign admin can add its quests and rumours")


@router.get("/campaigns/{campaign_id}/leads", response_model=list[LeadOut])
def list_leads(campaign_id: uuid.UUID, user: CurrentUser, db: DB, hub_id: uuid.UUID | None = None,
               kind: str | None = None) -> list[LeadOut]:
    m = get_membership(db, campaign_id, user)
    stmt = select(Lead).where(Lead.campaign_id == campaign_id).order_by(Lead.kind, Lead.title)
    if not m.is_dm:
        stmt = stmt.where(Lead.known_at.is_not(None))
    if hub_id:
        stmt = stmt.where(Lead.hub_id == hub_id)
    if kind:
        stmt = stmt.where(Lead.kind == kind)
    return _lead_out(db, m, list(db.scalars(stmt)))


@router.post("/campaigns/{campaign_id}/leads", response_model=LeadOut, status_code=201)
def create_lead(campaign_id: uuid.UUID, body: LeadIn, user: CurrentUser, db: DB) -> LeadOut:
    m = get_membership(db, campaign_id, user)
    require(m, Role.dm)
    _check_lead_hub(db, m, body.hub_id)
    lead = Lead(campaign_id=campaign_id, hub_id=body.hub_id, kind=body.kind, title=body.title, body=body.body,
                dm_notes=body.dm_notes, status=QuestStatus.open.value, created_by_id=user.id,
                known_at=utcnow() if body.known else None)
    db.add(lead)
    db.flush()
    audit(db, "lead.create", actor_id=user.id, campaign_id=campaign_id, target_type="lead", target_id=lead.id,
          kind=lead.kind, title=lead.title)
    _changed(db, campaign_id)
    return _lead_out(db, m, [lead])[0]


def _manage_lead(db: Session, lead_id: uuid.UUID, user: User) -> tuple[Lead, Membership]:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(404, "Not found")
    m = get_membership(db, lead.campaign_id, user)
    if not m.is_dm:
        raise HTTPException(404, "Not found")
    if not _can_manage_lead(db, m, lead.hub_id):
        raise HTTPException(403, "Only this hub's DMs or a campaign admin can do that")
    return lead, m


@router.patch("/leads/{lead_id}", response_model=LeadOut)
def update_lead(lead_id: uuid.UUID, body: LeadPatch, user: CurrentUser, db: DB) -> LeadOut:
    lead, m = _manage_lead(db, lead_id, user)
    changes = body.model_dump(exclude_unset=True)
    if "hub_id" in changes:
        _check_lead_hub(db, m, changes["hub_id"])
        lead.hub_id = changes["hub_id"]
    if changes.get("known") is not None:
        if changes["known"] and lead.known_at is None:
            lead.known_at = utcnow()
        elif not changes["known"]:
            lead.known_at = None
    if changes.get("status") is not None:
        if lead.kind != LeadKind.quest.value:
            raise HTTPException(422, "Only quests have a status")
        lead.status = changes["status"]
    for k in ("title", "body", "dm_notes"):
        if changes.get(k) is not None:
            setattr(lead, k, changes[k])
    audit(db, "lead.update", actor_id=user.id, campaign_id=lead.campaign_id, target_type="lead",
          target_id=lead.id, fields=sorted(changes))
    _changed(db, lead.campaign_id)
    return _lead_out(db, m, [lead])[0]


@router.delete("/leads/{lead_id}", status_code=204)
def delete_lead(lead_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    lead, _ = _manage_lead(db, lead_id, user)
    campaign_id = lead.campaign_id
    audit(db, "lead.delete", actor_id=user.id, campaign_id=campaign_id, target_type="lead", target_id=lead.id,
          title=lead.title)
    _refuse_if_gating(db, campaign_id, lead.id, at_hub=False)
    db.delete(lead)
    _changed(db, campaign_id)
    return Response(status_code=204)
