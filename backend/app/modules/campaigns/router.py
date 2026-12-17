import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import selectinload

from app.core.audit import AuditLog, audit
from app.core.deps import DB, CurrentUser, Membership, get_membership, require
from app.core.events import publish, publish_user
from app.modules.adventures.service import withdraw_member
from app.modules.campaigns.models import Campaign, CampaignMember, Role, new_join_code
from app.modules.campaigns.schemas import (
    AuditOut,
    CampaignIn,
    CampaignOut,
    CampaignPatch,
    JoinIn,
    MemberOut,
    MemberPatch,
)
from app.modules.discord.outbox import enqueue
from app.modules.discord.roles import apply_pending
from app.modules.ledger.service import ensure_system_currencies
from app.modules.maps.models import HexMap
from app.modules.notifications.service import flush_events
from app.rulesets import get_ruleset

router = APIRouter(prefix="/campaigns", tags=["campaigns"])


def _out(m: Membership) -> CampaignOut:
    c = m.campaign
    return CampaignOut(
        id=c.id,
        name=c.name,
        description=c.description,
        ruleset_key=c.ruleset_key,
        archived=c.archived,
        my_role=m.role,
        join_code=c.join_code if m.is_admin else None,
        timezone=c.timezone,
        char_auto_approve=c.char_auto_approve,
        char_limit_per_player=c.char_limit_per_player,
        default_starting_xp=c.default_starting_xp,
        default_starting_gold=c.default_starting_gold,
        progression=c.progression,
        signup_requires_approval=c.signup_requires_approval,
        waitlist_policy=c.waitlist_policy,
        player_proposals=c.player_proposals,
        stat_roll_formula=c.stat_roll_formula,
        hp_rolls=c.hp_rolls,
    )


@router.get("", response_model=list[CampaignOut])
def list_campaigns(user: CurrentUser, db: DB) -> list[CampaignOut]:
    rows = db.execute(
        select(Campaign, CampaignMember.role)
        .join(CampaignMember, CampaignMember.campaign_id == Campaign.id)
        .where(CampaignMember.user_id == user.id)
        .order_by(Campaign.name)
    ).all()
    out = [_out(Membership(c, user, Role(role))) for c, role in rows]
    if user.is_superuser:
        seen = {c.id for c, _ in rows}
        for c in db.scalars(select(Campaign).order_by(Campaign.name)):
            if c.id not in seen:
                out.append(_out(Membership(c, user, Role.admin)))
    return out


@router.post("", response_model=CampaignOut, status_code=201)
def create_campaign(body: CampaignIn, user: CurrentUser, db: DB) -> CampaignOut:
    if not user.is_superuser:
        raise HTTPException(403, "Only site administrators can create campaigns")
    get_ruleset(body.ruleset_key)  # 400s on unknown ruleset
    c = Campaign(name=body.name, description=body.description, ruleset_key=body.ruleset_key, created_by_id=user.id)
    db.add(c)
    db.flush()
    db.add(CampaignMember(campaign_id=c.id, user_id=user.id, role=Role.admin.value))
    db.add(HexMap(campaign_id=c.id, name="World map"))
    ensure_system_currencies(db, c.id)
    audit(db, "campaign.create", actor_id=user.id, campaign_id=c.id, target_type="campaign", target_id=c.id)
    db.commit()
    return _out(Membership(c, user, Role.admin))


@router.post("/join", response_model=CampaignOut)
def join_campaign(body: JoinIn, user: CurrentUser, db: DB) -> CampaignOut:
    c = db.scalar(select(Campaign).where(Campaign.join_code == body.code.strip()))
    if c is None or c.archived:
        raise HTTPException(404, "That invite code isn't valid")
    # ON CONFLICT DO NOTHING: a double click or two tabs joining at once must not fail.
    added = db.scalar(
        pg_insert(CampaignMember)
        .values(id=uuid.uuid4(), campaign_id=c.id, user_id=user.id, role=Role.player.value)
        .on_conflict_do_nothing(index_elements=["campaign_id", "user_id"])
        .returning(CampaignMember.id)
    )
    if added is not None:
        audit(db, "member.join", actor_id=user.id, campaign_id=c.id, target_type="user", target_id=user.id)
        apply_pending(db, c, user)  # a DM role they were given in Discord before joining
        enqueue(db, c.id, "member", user.id)
        db.commit()
        role = Role(db.scalar(select(CampaignMember.role).filter_by(campaign_id=c.id, user_id=user.id)))
    else:
        db.rollback()
        existing = db.scalar(select(CampaignMember).filter_by(campaign_id=c.id, user_id=user.id))
        role = Role(existing.role)
    return _out(Membership(c, user, role))


@router.get("/{campaign_id}", response_model=CampaignOut)
def get_campaign(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> CampaignOut:
    return _out(get_membership(db, campaign_id, user))


@router.patch("/{campaign_id}", response_model=CampaignOut)
def update_campaign(campaign_id: uuid.UUID, body: CampaignPatch, user: CurrentUser, db: DB) -> CampaignOut:
    m = get_membership(db, campaign_id, user)
    require(m, Role.admin)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(m.campaign, k, v)
    audit(db, "campaign.update", actor_id=user.id, campaign_id=campaign_id, fields=sorted(changes))
    db.commit()
    return _out(m)


@router.post("/{campaign_id}/join-code", response_model=CampaignOut)
def rotate_join_code(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> CampaignOut:
    m = get_membership(db, campaign_id, user)
    require(m, Role.admin)
    m.campaign.join_code = new_join_code()
    audit(db, "campaign.join_code.rotate", actor_id=user.id, campaign_id=campaign_id)
    db.commit()
    return _out(m)


@router.get("/{campaign_id}/members", response_model=list[MemberOut])
def list_members(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> list[MemberOut]:
    get_membership(db, campaign_id, user)
    rows = db.scalars(
        select(CampaignMember).where(CampaignMember.campaign_id == campaign_id).options(selectinload(CampaignMember.user))
    ).all()
    return [
        MemberOut(
            user_id=r.user_id,
            display_name=r.user.display_name,
            username=r.user.username,
            avatar_url=r.user.avatar_url,
            role=Role(r.role),
        )
        for r in sorted(rows, key=lambda r: (-Role(r.role).rank, r.user.display_name.lower()))
    ]


def _admin_count(db, campaign_id: uuid.UUID) -> int:
    return len(db.scalars(select(CampaignMember).filter_by(campaign_id=campaign_id, role=Role.admin.value)).all())


@router.patch("/{campaign_id}/members/{user_id}", response_model=MemberOut)
def set_member_role(
    campaign_id: uuid.UUID, user_id: uuid.UUID, body: MemberPatch, user: CurrentUser, db: DB
) -> MemberOut:
    m = get_membership(db, campaign_id, user)
    require(m, Role.admin)
    target = db.scalar(select(CampaignMember).filter_by(campaign_id=campaign_id, user_id=user_id))
    if target is None:
        raise HTTPException(404, "Member not found")
    if target.role == Role.admin.value and body.role is not Role.admin and _admin_count(db, campaign_id) <= 1:
        raise HTTPException(409, "A campaign needs at least one admin")
    old = target.role
    target.role = body.role.value
    audit(
        db, "member.role", actor_id=user.id, campaign_id=campaign_id, target_type="user", target_id=user_id,
        old=old, new=body.role.value,
    )
    enqueue(db, campaign_id, "member", user_id)
    db.commit()
    publish_user(user_id, "membership.changed", campaign_id=campaign_id)
    return MemberOut(
        user_id=target.user_id,
        display_name=target.user.display_name,
        username=target.user.username,
        avatar_url=target.user.avatar_url,
        role=body.role,
    )


@router.delete("/{campaign_id}/members/{user_id}", status_code=204)
def remove_member(campaign_id: uuid.UUID, user_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    m = get_membership(db, campaign_id, user)
    if user_id != user.id:
        require(m, Role.admin)
    target = db.scalar(select(CampaignMember).filter_by(campaign_id=campaign_id, user_id=user_id))
    if target is None:
        raise HTTPException(404, "Member not found")
    if target.role == Role.admin.value and _admin_count(db, campaign_id) <= 1:
        raise HTTPException(409, "A campaign needs at least one admin")
    withdraw_member(db, campaign_id, user_id)
    db.delete(target)
    audit(db, "member.remove", actor_id=user.id, campaign_id=campaign_id, target_type="user", target_id=user_id)
    enqueue(db, campaign_id, "member", user_id)
    db.commit()
    flush_events(db)
    publish(campaign_id, "adventures.updated")
    publish_user(user_id, "membership.changed", campaign_id=campaign_id)


@router.get("/{campaign_id}/audit", response_model=list[AuditOut])
def audit_log(campaign_id: uuid.UUID, user: CurrentUser, db: DB, limit: int = 100) -> list[AuditLog]:
    m = get_membership(db, campaign_id, user)
    require(m, Role.admin)
    return list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.campaign_id == campaign_id)
            .order_by(AuditLog.created_at.desc())
            .limit(min(max(limit, 1), 500))
        )
    )
