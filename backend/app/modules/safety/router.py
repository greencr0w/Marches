"""Table safety: the campaign's lines and veils, each member's private limits, content notes on
adventures (see adventures) and concerns raised with the admins."""

import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, get_membership, require
from app.modules.adventures.models import ACTIVE_SIGNUP, Adventure, Signup
from app.modules.campaigns.models import CampaignMember, Role
from app.modules.notifications.service import flush_events, notify
from app.modules.safety.models import SafetyReport
from app.modules.safety.service import clean
from app.modules.users.models import User

router = APIRouter(tags=["safety"])


class TableSafety(BaseModel):
    lines: list[str] = Field(default_factory=list, max_length=50)  # never in the game
    veils: list[str] = Field(default_factory=list, max_length=50)  # happens off screen
    tools: str = Field("", max_length=4000)  # how the table pauses, skips or checks in
    content_notes: list[str] = Field(default_factory=list, max_length=60)  # offered to DMs on adventures

    _clean = field_validator("lines", "veils", "content_notes")(clean)


class MyLimits(BaseModel):
    lines: list[str] = Field(default_factory=list, max_length=50)
    veils: list[str] = Field(default_factory=list, max_length=50)
    note: str = Field("", max_length=1000)

    _clean = field_validator("lines", "veils")(clean)


class PartyMember(BaseModel):
    user_id: uuid.UUID
    name: str
    lines: list[str]
    veils: list[str]
    note: str


class PartySafety(BaseModel):
    members: list[PartyMember]
    # Content notes on this adventure that hit someone's line.
    conflicts: list[str]


class ReportIn(BaseModel):
    text: str = Field(min_length=3, max_length=5000)
    adventure_id: uuid.UUID | None = None
    anonymous: bool = True


class ReportPatch(BaseModel):
    status: str = Field(pattern="^(open|resolved)$")
    response: str = Field("", max_length=5000)


class ReportOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    adventure_id: uuid.UUID | None
    adventure_title: str | None
    author_name: str | None  # None = anonymous
    mine: bool
    text: str
    status: str
    response: str
    resolved_at: datetime | None


@router.get("/campaigns/{campaign_id}/safety", response_model=TableSafety)
def get_table_safety(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> TableSafety:
    m = get_membership(db, campaign_id, user)
    return TableSafety.model_validate(m.campaign.safety or {})


@router.put("/campaigns/{campaign_id}/safety", response_model=TableSafety)
def put_table_safety(campaign_id: uuid.UUID, body: TableSafety, user: CurrentUser, db: DB) -> TableSafety:
    m = get_membership(db, campaign_id, user)
    require(m, Role.admin)
    m.campaign.safety = body.model_dump()
    audit(db, "campaign.safety", actor_id=user.id, campaign_id=campaign_id)
    db.commit()
    return body


def _member(db, campaign_id: uuid.UUID, user: User) -> CampaignMember:
    mem = db.scalar(select(CampaignMember).where(CampaignMember.campaign_id == campaign_id,
                                                  CampaignMember.user_id == user.id))
    if mem is None:
        raise HTTPException(409, "Join the campaign first")
    return mem


@router.get("/campaigns/{campaign_id}/my-safety", response_model=MyLimits)
def get_my_limits(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> MyLimits:
    get_membership(db, campaign_id, user)
    mem = db.scalar(select(CampaignMember).where(CampaignMember.campaign_id == campaign_id,
                                                  CampaignMember.user_id == user.id))
    return MyLimits.model_validate((mem.safety if mem else None) or {})


@router.put("/campaigns/{campaign_id}/my-safety", response_model=MyLimits)
def put_my_limits(campaign_id: uuid.UUID, body: MyLimits, user: CurrentUser, db: DB) -> MyLimits:
    """Private: only the member and the campaign's DMs see these. Not audited, to keep them private."""
    get_membership(db, campaign_id, user)
    _member(db, campaign_id, user).safety = body.model_dump()
    db.commit()
    return body


@router.get("/adventures/{adv_id}/party-safety", response_model=PartySafety)
def party_safety(adv_id: uuid.UUID, user: CurrentUser, db: DB) -> PartySafety:
    """For the adventure's DM and admins: the limits of everyone signed up, and which content notes clash."""
    adv = db.get(Adventure, adv_id)
    if adv is None:
        raise HTTPException(404, "Adventure not found")
    m = get_membership(db, adv.campaign_id, user)
    if not (m.is_admin or (m.is_dm and adv.dm_id == user.id)):
        raise HTTPException(403, "Only this adventure's DM or a campaign admin can see this")
    uids = set(db.scalars(select(Signup.user_id).where(
        Signup.adventure_id == adv.id, Signup.status.in_((*ACTIVE_SIGNUP, "attended")))))
    rows = db.execute(select(CampaignMember, User).join(User, User.id == CampaignMember.user_id).where(
        CampaignMember.campaign_id == adv.campaign_id, CampaignMember.user_id.in_(uids))) if uids else []
    members, lines = [], set()
    for mem, u in rows:
        lim = MyLimits.model_validate(mem.safety or {})
        if lim.lines or lim.veils or lim.note:
            members.append(PartyMember(user_id=u.id, name=u.display_name, **lim.model_dump()))
            lines |= {x.casefold() for x in lim.lines}
    members.sort(key=lambda p: p.name.casefold())
    return PartySafety(members=members, conflicts=[n for n in (adv.content_notes or []) if n.casefold() in lines])


def _reports_out(db, reports: list[SafetyReport], user: User) -> list[ReportOut]:
    names = {u.id: u.display_name for u in db.scalars(select(User).where(
        User.id.in_({r.author_id for r in reports if r.author_id})))}
    titles = {a.id: a.title for a in db.scalars(select(Adventure).where(
        Adventure.id.in_({r.adventure_id for r in reports if r.adventure_id})))}
    return [ReportOut(id=r.id, created_at=r.created_at, adventure_id=r.adventure_id,
                      adventure_title=titles.get(r.adventure_id), author_name=names.get(r.author_id),
                      mine=r.author_id == user.id, text=r.text, status=r.status, response=r.response,
                      resolved_at=r.resolved_at) for r in reports]


@router.post("/campaigns/{campaign_id}/safety-reports", response_model=ReportOut, status_code=201)
def raise_concern(campaign_id: uuid.UUID, body: ReportIn, user: CurrentUser, db: DB) -> ReportOut:
    """Tell the campaign's admins about something that went wrong. Anonymous by default: the author
    isn't stored, so it can't be traced later either."""
    m = get_membership(db, campaign_id, user)
    if body.adventure_id is not None:
        adv = db.get(Adventure, body.adventure_id)
        if adv is None or adv.campaign_id != campaign_id:
            raise HTTPException(422, "Unknown adventure")
    r = SafetyReport(campaign_id=campaign_id, adventure_id=body.adventure_id,
                     author_id=None if body.anonymous else user.id, text=body.text.strip(), status="open")
    db.add(r)
    db.flush()
    admins = set(db.scalars(select(CampaignMember.user_id).where(
        CampaignMember.campaign_id == campaign_id, CampaignMember.role == Role.admin.value)))
    if m.campaign.created_by_id:
        admins.add(m.campaign.created_by_id)
    for uid in admins - {user.id}:
        notify(db, uid, campaign_id, "safety.report", "Someone raised a table-safety concern.",
               f"/c/{campaign_id}/safety", report_id=r.id)
    db.commit()
    flush_events(db)
    return _reports_out(db, [r], user)[0]


@router.get("/campaigns/{campaign_id}/safety-reports", response_model=list[ReportOut])
def list_reports(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> list[ReportOut]:
    """Admins see every concern; everyone else sees the ones they signed with their name."""
    m = get_membership(db, campaign_id, user)
    stmt = select(SafetyReport).where(SafetyReport.campaign_id == campaign_id)
    if not m.is_admin:
        stmt = stmt.where(SafetyReport.author_id == user.id)
    return _reports_out(db, list(db.scalars(stmt.order_by(SafetyReport.created_at.desc()).limit(200))), user)


@router.patch("/safety-reports/{report_id}", response_model=ReportOut)
def update_report(report_id: uuid.UUID, body: ReportPatch, user: CurrentUser, db: DB) -> ReportOut:
    r = db.get(SafetyReport, report_id)
    if r is None:
        raise HTTPException(404, "Not found")
    m = get_membership(db, r.campaign_id, user)
    if not m.is_admin:
        raise HTTPException(404, "Not found")
    r.status, r.response = body.status, body.response
    r.resolved_at = utcnow() if body.status == "resolved" else None
    r.resolved_by_id = user.id if body.status == "resolved" else None
    if r.author_id and body.status == "resolved":
        notify(db, r.author_id, r.campaign_id, "safety.resolved", "An admin answered the concern you raised.",
               f"/c/{r.campaign_id}/safety", report_id=r.id)
    audit(db, "safety.report", actor_id=user.id, campaign_id=r.campaign_id, target_type="safety_report",
          target_id=r.id, status=body.status)
    db.commit()
    flush_events(db)
    return _reports_out(db, [r], user)[0]
