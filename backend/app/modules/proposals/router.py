"""Player-proposed adventures ("classic" West Marches): players pitch where they want to go, others
say they're in, and a DM claims the pitch, which makes it a draft adventure owned by that DM.
When that adventure opens, the proposer and everyone who said they were in are told first."""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, Membership, get_membership, require
from app.core.events import publish
from app.modules.adventures.models import Adventure, AdventureStatus
from app.modules.campaigns.models import CampaignMember, Role
from app.modules.characters.models import Character, CharacterStatus
from app.modules.discord.outbox import post as discord_post
from app.modules.hubs.models import Hub
from app.modules.notifications.service import flush_events, notify
from app.modules.proposals.models import AdventureProposal, ProposalInterest, ProposalStatus
from app.modules.users.models import User

router = APIRouter(tags=["proposals"])

StatusT = Literal["open", "claimed", "declined", "withdrawn"]


class ProposalIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    pitch: str = Field(default="", max_length=5000)
    destination: str = Field(default="", max_length=160)
    hub_id: uuid.UUID | None = None
    level_min: int = Field(default=1, ge=1, le=20)
    level_max: int = Field(default=20, ge=1, le=20)
    when: str = Field(default="", max_length=200)
    character_id: uuid.UUID | None = None  # the proposer's own character, if they're going

    @model_validator(mode="after")
    def _levels(self):
        if self.level_min > self.level_max:
            raise ValueError("The lowest level can't be above the highest")
        return self


class ProposalPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    pitch: str | None = Field(default=None, max_length=5000)
    destination: str | None = Field(default=None, max_length=160)
    hub_id: uuid.UUID | None = None
    level_min: int | None = Field(default=None, ge=1, le=20)
    level_max: int | None = Field(default=None, ge=1, le=20)
    when: str | None = Field(default=None, max_length=200)


class InterestIn(BaseModel):
    character_id: uuid.UUID | None = None


class DeclineIn(BaseModel):
    reason: str = Field(default="", max_length=500)


class Interested(BaseModel):
    user_id: uuid.UUID
    name: str
    character_id: uuid.UUID | None
    character_name: str | None


class ProposalOut(BaseModel):
    id: uuid.UUID
    campaign_id: uuid.UUID
    title: str
    pitch: str
    destination: str
    hub_id: uuid.UUID | None
    hub_name: str | None
    level_min: int
    level_max: int
    when: str
    status: StatusT
    author_id: uuid.UUID | None
    author_name: str | None
    created_at: datetime
    interested: list[Interested]
    decided_by_name: str | None
    decided_at: datetime | None
    decline_reason: str
    adventure_id: uuid.UUID | None
    i_am_in: bool
    can_edit: bool  # author, while open
    can_decide: bool  # DMs, while open


def _names(db: Session, ids: set) -> dict:
    ids = {i for i in ids if i}
    return {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


def _out(db: Session, m: Membership, props: list[AdventureProposal]) -> list[ProposalOut]:
    if not props:
        return []
    interest = list(db.scalars(
        select(ProposalInterest).where(ProposalInterest.proposal_id.in_([p.id for p in props]))
        .order_by(ProposalInterest.created_at)
    ))
    users = _names(db, {p.author_id for p in props} | {p.decided_by_id for p in props} | {i.user_id for i in interest})
    char_ids = {i.character_id for i in interest if i.character_id}
    chars = dict(db.execute(select(Character.id, Character.name).where(Character.id.in_(char_ids))).all()) \
        if char_ids else {}
    hub_ids = {p.hub_id for p in props if p.hub_id}
    hubs = dict(db.execute(select(Hub.id, Hub.name).where(Hub.id.in_(hub_ids))).all()) if hub_ids else {}
    by_prop: dict[uuid.UUID, list[ProposalInterest]] = {}
    for i in interest:
        by_prop.setdefault(i.proposal_id, []).append(i)
    is_open = ProposalStatus.open.value
    out = []
    for p in props:
        mine = by_prop.get(p.id, [])
        out.append(ProposalOut(
            id=p.id, campaign_id=p.campaign_id, title=p.title, pitch=p.pitch, destination=p.destination,
            hub_id=p.hub_id if p.hub_id in hubs else None, hub_name=hubs.get(p.hub_id), level_min=p.level_min,
            level_max=p.level_max, when=p.when, status=p.status, author_id=p.author_id,
            author_name=users.get(p.author_id), created_at=p.created_at,
            interested=[Interested(user_id=i.user_id, name=users.get(i.user_id, "?"), character_id=i.character_id,
                                   character_name=chars.get(i.character_id)) for i in mine],
            decided_by_name=users.get(p.decided_by_id), decided_at=p.decided_at, decline_reason=p.decline_reason,
            adventure_id=p.adventure_id if m.is_dm or _adventure_public(db, p.adventure_id) else None,
            i_am_in=any(i.user_id == m.user.id for i in mine),
            can_edit=p.author_id == m.user.id and p.status == is_open,
            can_decide=m.is_dm and p.status == is_open,
        ))
    return out


def _adventure_public(db: Session, adv_id: uuid.UUID | None) -> bool:
    """Players get the link once the adventure itself is out of draft."""
    if adv_id is None:
        return False
    status = db.scalar(select(Adventure.status).where(Adventure.id == adv_id))
    return status is not None and status != AdventureStatus.draft.value


def _load(db: Session, proposal_id: uuid.UUID, user: User) -> tuple[AdventureProposal, Membership]:
    p = db.get(AdventureProposal, proposal_id)
    if p is None:
        raise HTTPException(404, "Proposal not found")
    return p, get_membership(db, p.campaign_id, user)


def _check_open(p: AdventureProposal) -> None:
    if p.status != ProposalStatus.open.value:
        raise HTTPException(409, f"This proposal is already {p.status}")


def _check_character(db: Session, m: Membership, character_id: uuid.UUID | None) -> None:
    if character_id is None:
        return
    c = db.get(Character, character_id)
    if c is None or c.campaign_id != m.campaign.id or c.owner_id != m.user.id:
        raise HTTPException(422, "Pick one of your own characters")
    if c.status != CharacterStatus.active.value:
        raise HTTPException(422, f"{c.name} isn't an active character")


def _check_hub(db: Session, m: Membership, hub_id: uuid.UUID | None) -> None:
    if hub_id is None:
        return
    hub = db.get(Hub, hub_id)
    if hub is None or hub.campaign_id != m.campaign.id or (not m.is_dm and hub.discovered_at is None):
        raise HTTPException(422, "Hub not found")


def _set_interest(db: Session, p: AdventureProposal, user_id: uuid.UUID, character_id: uuid.UUID | None) -> None:
    existing = db.scalar(select(ProposalInterest).where(
        ProposalInterest.proposal_id == p.id, ProposalInterest.user_id == user_id,
    ))
    if existing:
        existing.character_id = character_id
    else:
        db.add(ProposalInterest(proposal_id=p.id, user_id=user_id, character_id=character_id))


def _dm_ids(db: Session, campaign_id: uuid.UUID) -> list[uuid.UUID]:
    return list(db.scalars(select(CampaignMember.user_id).where(
        CampaignMember.campaign_id == campaign_id, CampaignMember.role.in_((Role.dm.value, Role.admin.value)),
    )))


def _link(p: AdventureProposal) -> str:
    return f"/c/{p.campaign_id}/adventures?tab=proposals#proposal-{p.id}"


def _commit(db: Session, p: AdventureProposal) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "That changed while you were looking. Reload and try again.") from None
    flush_events(db)
    publish(p.campaign_id, "adventures.updated", proposal_id=p.id)


@router.get("/campaigns/{campaign_id}/proposals", response_model=list[ProposalOut])
def list_proposals(campaign_id: uuid.UUID, user: CurrentUser, db: DB, status: StatusT | None = None,
                   limit: int = 100) -> list[ProposalOut]:
    m = get_membership(db, campaign_id, user)
    stmt = select(AdventureProposal).where(AdventureProposal.campaign_id == campaign_id)
    if status:
        stmt = stmt.where(AdventureProposal.status == status)
    stmt = stmt.order_by(
        (AdventureProposal.status != ProposalStatus.open.value), AdventureProposal.created_at.desc()
    ).limit(min(max(limit, 1), 500))
    return _out(db, m, list(db.scalars(stmt)))


@router.get("/proposals/{proposal_id}", response_model=ProposalOut)
def get_proposal(proposal_id: uuid.UUID, user: CurrentUser, db: DB) -> ProposalOut:
    p, m = _load(db, proposal_id, user)
    return _out(db, m, [p])[0]


@router.post("/campaigns/{campaign_id}/proposals", response_model=ProposalOut, status_code=201)
def create_proposal(campaign_id: uuid.UUID, body: ProposalIn, user: CurrentUser, db: DB) -> ProposalOut:
    m = get_membership(db, campaign_id, user)
    if not m.campaign.player_proposals and not m.is_dm:
        raise HTTPException(409, "This campaign doesn't take adventure proposals from players")
    open_mine = db.scalar(select(AdventureProposal.id).where(
        AdventureProposal.campaign_id == campaign_id, AdventureProposal.author_id == user.id,
        AdventureProposal.status == ProposalStatus.open.value,
    ).limit(1).offset(4))
    if open_mine and not m.is_dm:
        raise HTTPException(409, "You already have 5 open proposals. Withdraw one first.")
    _check_character(db, m, body.character_id)
    _check_hub(db, m, body.hub_id)
    p = AdventureProposal(campaign_id=campaign_id, author_id=user.id,
                          **body.model_dump(exclude={"character_id"}))
    db.add(p)
    db.flush()
    _set_interest(db, p, user.id, body.character_id)
    for dm in _dm_ids(db, campaign_id):
        if dm != user.id:
            notify(db, dm, campaign_id, "proposal.new", f"{user.display_name} proposed an adventure: “{p.title}”",
                   _link(p), proposal_id=p.id)
    levels = f"levels {p.level_min}–{p.level_max}"
    discord_post(db, campaign_id, "proposals_channel_id",
                 f"💡 **{user.display_name}** proposed an adventure: **{p.title}** ({levels})"
                 f"{f' · {p.destination}' if p.destination else ''}\n{p.pitch[:600]}")
    audit(db, "proposal.create", actor_id=user.id, campaign_id=campaign_id, target_type="proposal",
          target_id=p.id, title=p.title)
    _commit(db, p)
    return _out(db, m, [p])[0]


@router.patch("/proposals/{proposal_id}", response_model=ProposalOut)
def update_proposal(proposal_id: uuid.UUID, body: ProposalPatch, user: CurrentUser, db: DB) -> ProposalOut:
    p, m = _load(db, proposal_id, user)
    if p.author_id != user.id:
        raise HTTPException(403, "Only the player who proposed it can change it")
    _check_open(p)
    changes = body.model_dump(exclude_unset=True)
    if "hub_id" in changes:
        _check_hub(db, m, changes["hub_id"])
    for k, v in changes.items():
        setattr(p, k, v)
    if p.level_min > p.level_max:
        raise HTTPException(422, "The lowest level can't be above the highest")
    _commit(db, p)
    return _out(db, m, [p])[0]


@router.post("/proposals/{proposal_id}/interest", response_model=ProposalOut)
def join_interest(proposal_id: uuid.UUID, body: InterestIn, user: CurrentUser, db: DB) -> ProposalOut:
    p, m = _load(db, proposal_id, user)
    _check_open(p)
    _check_character(db, m, body.character_id)
    _set_interest(db, p, user.id, body.character_id)
    _commit(db, p)
    return _out(db, m, [p])[0]


@router.delete("/proposals/{proposal_id}/interest", response_model=ProposalOut)
def leave_interest(proposal_id: uuid.UUID, user: CurrentUser, db: DB) -> ProposalOut:
    p, m = _load(db, proposal_id, user)
    _check_open(p)
    db.execute(delete(ProposalInterest).where(ProposalInterest.proposal_id == p.id, ProposalInterest.user_id == user.id))
    _commit(db, p)
    return _out(db, m, [p])[0]


@router.post("/proposals/{proposal_id}/withdraw", response_model=ProposalOut)
def withdraw_proposal(proposal_id: uuid.UUID, user: CurrentUser, db: DB) -> ProposalOut:
    p, m = _load(db, proposal_id, user)
    if p.author_id != user.id:
        raise HTTPException(403, "Only the player who proposed it can withdraw it")
    _check_open(p)
    p.status, p.decided_at = ProposalStatus.withdrawn.value, utcnow()
    audit(db, "proposal.withdraw", actor_id=user.id, campaign_id=p.campaign_id, target_type="proposal",
          target_id=p.id)
    _commit(db, p)
    return _out(db, m, [p])[0]


def _tell_party(db: Session, p: AdventureProposal, except_id: uuid.UUID, kind: str, text: str, link: str) -> None:
    users = set(db.scalars(select(ProposalInterest.user_id).where(ProposalInterest.proposal_id == p.id)))
    if p.author_id:
        users.add(p.author_id)
    for u in users - {except_id}:
        notify(db, u, p.campaign_id, kind, text, link, proposal_id=p.id)


@router.post("/proposals/{proposal_id}/claim", response_model=ProposalOut)
def claim_proposal(proposal_id: uuid.UUID, user: CurrentUser, db: DB) -> ProposalOut:
    """The DM takes it on: a draft adventure with the pitch filled in, for them to schedule and publish."""
    p, m = _load(db, proposal_id, user)
    require(m, Role.dm)
    db.execute(select(AdventureProposal.id).where(AdventureProposal.id == p.id).with_for_update())
    db.refresh(p)
    _check_open(p)
    who = db.scalar(select(User.display_name).where(User.id == p.author_id)) if p.author_id else None
    summary = p.pitch
    if p.when:
        summary += f"\n\nWhen the players would like to go: {p.when}"
    if who:
        summary += f"\n\nProposed by {who}."
    adv = Adventure(
        campaign_id=p.campaign_id, dm_id=user.id, title=p.title, summary=summary.strip(),
        destination=p.destination, hub_id=p.hub_id, level_min=p.level_min, level_max=p.level_max,
        signup_mode="approval" if m.campaign.signup_requires_approval else "auto",
        status=AdventureStatus.draft.value,
    )
    db.add(adv)
    db.flush()
    p.status, p.decided_by_id, p.decided_at, p.adventure_id = ProposalStatus.claimed.value, user.id, utcnow(), adv.id
    _tell_party(db, p, user.id, "proposal.claimed",
                f"{user.display_name} will run “{p.title}”. You'll hear when it opens for signups.", _link(p))
    discord_post(db, p.campaign_id, "proposals_channel_id",
                 f"✅ **{user.display_name}** claimed the proposal **{p.title}**. Watch for it to open.")
    audit(db, "proposal.claim", actor_id=user.id, campaign_id=p.campaign_id, target_type="proposal",
          target_id=p.id, adventure_id=adv.id)
    _commit(db, p)
    return _out(db, m, [p])[0]


@router.post("/proposals/{proposal_id}/decline", response_model=ProposalOut)
def decline_proposal(proposal_id: uuid.UUID, body: DeclineIn, user: CurrentUser, db: DB) -> ProposalOut:
    p, m = _load(db, proposal_id, user)
    require(m, Role.dm)
    _check_open(p)
    p.status, p.decided_by_id, p.decided_at = ProposalStatus.declined.value, user.id, utcnow()
    p.decline_reason = body.reason.strip()
    _tell_party(db, p, user.id, "proposal.declined",
                f"“{p.title}” was declined{f': {p.decline_reason}' if p.decline_reason else ''}.", _link(p))
    audit(db, "proposal.decline", actor_id=user.id, campaign_id=p.campaign_id, target_type="proposal",
          target_id=p.id, reason=p.decline_reason)
    _commit(db, p)
    return _out(db, m, [p])[0]


def announce_claimed_open(db: Session, adv: Adventure) -> set[uuid.UUID]:
    """Called when an adventure opens. If it came from a proposal, tell its proposer and everyone who
    said they were in, whatever their alert settings. Returns who was told."""
    p = db.scalar(select(AdventureProposal).where(AdventureProposal.adventure_id == adv.id))
    if p is None:
        return set()
    users = set(db.scalars(select(ProposalInterest.user_id).where(ProposalInterest.proposal_id == p.id)))
    if p.author_id:
        users.add(p.author_id)
    users.discard(adv.dm_id)
    for u in users:
        notify(db, u, adv.campaign_id, "adventure.new",
               f"“{adv.title}”, the adventure you wanted, is open for signups.",
               f"/c/{adv.campaign_id}/adventures/{adv.id}", adventure_id=adv.id)
    return users
