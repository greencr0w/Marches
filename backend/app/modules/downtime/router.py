"""Downtime activities and crafting: players ask, costs come off the ledger and inventory, and
results go on in one economy transaction (which a DM can reverse as a whole)."""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, Membership, get_membership, require
from app.modules.campaigns.models import CampaignMember, Role
from app.modules.characters.models import Character, CharacterStatus
from app.modules.downtime.models import DowntimeActivity, DowntimeRequest
from app.modules.economy.models import EconomyTxn, Item, TxnKind
from app.modules.economy.router import cur_map, done, summary
from app.modules.economy.service import Writer, lock_characters
from app.modules.notifications.service import notify
from app.modules.users.models import User

router = APIRouter(tags=["downtime"])


class ItemQty(BaseModel):
    item_id: uuid.UUID
    quantity: int = Field(ge=1, le=10_000)


class ActivityIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=5000)
    kind: Literal["activity", "craft"] = "activity"
    costs: dict[str, int] = Field(default_factory=dict)
    inputs: list[ItemQty] = Field(default_factory=list, max_length=20)
    outputs: list[ItemQty] = Field(default_factory=list, max_length=20)
    rewards: dict[str, int] = Field(default_factory=dict)
    needs_approval: bool = True
    active: bool = True


class ActivityPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    description: str | None = Field(None, max_length=5000)
    costs: dict[str, int] | None = None
    inputs: list[ItemQty] | None = Field(None, max_length=20)
    outputs: list[ItemQty] | None = Field(None, max_length=20)
    rewards: dict[str, int] | None = None
    needs_approval: bool | None = None
    active: bool | None = None


class ItemLine(BaseModel):
    item_id: uuid.UUID
    name: str
    quantity: int


class ActivityOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    kind: str
    costs: dict[str, int]
    inputs: list[ItemLine]
    outputs: list[ItemLine]
    rewards: dict[str, int]
    needs_approval: bool
    active: bool


class RequestIn(BaseModel):
    activity_id: uuid.UUID
    character_id: uuid.UUID
    times: int = Field(1, ge=1, le=50)
    note: str = Field("", max_length=2000)


class DecideIn(BaseModel):
    decision: Literal["approve", "reject"]
    result: str = Field("", max_length=5000)
    # Extra results beyond the activity's own (a lucky find while carousing).
    extra_items: list[ItemQty] = Field(default_factory=list, max_length=20)
    extra_coins: dict[str, int] = Field(default_factory=dict)


class RequestOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    activity_id: uuid.UUID | None
    activity_name: str
    character_id: uuid.UUID
    character_name: str
    player_name: str | None
    times: int
    note: str
    status: str
    result: str
    decided_at: datetime | None
    txn_summary: str | None
    can_decide: bool
    can_withdraw: bool


def _check_spec(db: Session, campaign_id: uuid.UUID, costs: dict, items: list, rewards: dict) -> None:
    curs = cur_map(db, campaign_id)
    for k, v in {**costs, **rewards}.items():
        if k not in curs:
            raise HTTPException(422, f"Unknown currency “{k}”")
        if v < 0:
            raise HTTPException(422, "Amounts are positive; costs are taken, rewards given")
    ids = {i["item_id"] if isinstance(i, dict) else i.item_id for i in items}
    if ids:
        found = set(db.scalars(select(Item.id).where(Item.id.in_(ids), Item.campaign_id == campaign_id)))
        if found != ids:
            raise HTTPException(422, "Unknown item")


def _activities_out(db: Session, acts: list[DowntimeActivity]) -> list[ActivityOut]:
    ids = {uuid.UUID(str(x["item_id"])) for a in acts for x in (a.inputs or []) + (a.outputs or [])}
    names = {i.id: i.name for i in db.scalars(select(Item).where(Item.id.in_(ids)))} if ids else {}

    def lines(xs):
        return [ItemLine(item_id=x["item_id"], name=names.get(uuid.UUID(str(x["item_id"])), "?"), quantity=x["quantity"])
                for x in xs or []]

    return [ActivityOut(id=a.id, name=a.name, description=a.description, kind=a.kind, costs=a.costs or {},
                        inputs=lines(a.inputs), outputs=lines(a.outputs), rewards=a.rewards or {},
                        needs_approval=a.needs_approval, active=a.active) for a in acts]


def _dump(items: list[ItemQty]) -> list[dict]:
    return [{"item_id": str(i.item_id), "quantity": i.quantity} for i in items]


@router.get("/campaigns/{campaign_id}/downtime-activities", response_model=list[ActivityOut])
def list_activities(campaign_id: uuid.UUID, user: CurrentUser, db: DB, include_inactive: bool = False) -> list[ActivityOut]:
    m = get_membership(db, campaign_id, user)
    stmt = select(DowntimeActivity).where(DowntimeActivity.campaign_id == campaign_id)
    if not (include_inactive and m.is_dm):
        stmt = stmt.where(DowntimeActivity.active.is_(True))
    return _activities_out(db, list(db.scalars(stmt.order_by(DowntimeActivity.kind, DowntimeActivity.name))))


@router.post("/campaigns/{campaign_id}/downtime-activities", response_model=ActivityOut, status_code=201)
def create_activity(campaign_id: uuid.UUID, body: ActivityIn, user: CurrentUser, db: DB) -> ActivityOut:
    m = get_membership(db, campaign_id, user)
    require(m, Role.dm)
    _check_spec(db, campaign_id, body.costs, body.inputs + body.outputs, body.rewards)
    if body.kind == "craft" and not body.outputs:
        raise HTTPException(422, "A recipe needs something it makes")
    a = DowntimeActivity(campaign_id=campaign_id, name=body.name, description=body.description, kind=body.kind,
                         costs=body.costs, inputs=_dump(body.inputs), outputs=_dump(body.outputs), rewards=body.rewards,
                         needs_approval=body.needs_approval, active=body.active)
    db.add(a)
    db.flush()
    audit(db, "downtime.activity_create", actor_id=user.id, campaign_id=campaign_id, target_type="downtime_activity",
          target_id=a.id, name=a.name)
    db.commit()
    return _activities_out(db, [a])[0]


def _activity(db: Session, activity_id: uuid.UUID, user: User) -> tuple[DowntimeActivity, Membership]:
    a = db.get(DowntimeActivity, activity_id)
    if a is None:
        raise HTTPException(404, "Activity not found")
    m = get_membership(db, a.campaign_id, user)
    require(m, Role.dm)
    return a, m


@router.patch("/downtime-activities/{activity_id}", response_model=ActivityOut)
def update_activity(activity_id: uuid.UUID, body: ActivityPatch, user: CurrentUser, db: DB) -> ActivityOut:
    a, _ = _activity(db, activity_id, user)
    ch = body.model_dump(exclude_unset=True, exclude_none=True)
    _check_spec(db, a.campaign_id, ch.get("costs", {}), (body.inputs or []) + (body.outputs or []), ch.get("rewards", {}))
    for k in ("inputs", "outputs"):
        if k in ch:
            ch[k] = _dump(getattr(body, k))
    for k, v in ch.items():
        setattr(a, k, v)
    audit(db, "downtime.activity_update", actor_id=user.id, campaign_id=a.campaign_id, target_type="downtime_activity",
          target_id=a.id, fields=sorted(ch))
    db.commit()
    return _activities_out(db, [a])[0]


@router.delete("/downtime-activities/{activity_id}", status_code=204)
def delete_activity(activity_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    """Past requests keep the activity's name."""
    a, _ = _activity(db, activity_id, user)
    audit(db, "downtime.activity_delete", actor_id=user.id, campaign_id=a.campaign_id, target_type="downtime_activity",
          target_id=a.id, name=a.name)
    db.delete(a)
    db.commit()


# ---- requests -----------------------------------------------------------------------------------


def _requests_out(db: Session, reqs: list[DowntimeRequest], m: Membership) -> list[RequestOut]:
    chars = {c.id: c for c in db.scalars(select(Character).where(Character.id.in_({r.character_id for r in reqs})))} if reqs else {}
    users = {u.id: u.display_name for u in db.scalars(select(User).where(
        User.id.in_({c.owner_id for c in chars.values() if c.owner_id})))} if chars else {}
    txns = {t.id: t.summary for t in db.scalars(select(EconomyTxn).where(
        EconomyTxn.id.in_({r.txn_id for r in reqs if r.txn_id})))} if reqs else {}
    return [RequestOut(
        id=r.id, created_at=r.created_at, activity_id=r.activity_id, activity_name=r.activity_name,
        character_id=r.character_id, character_name=chars[r.character_id].name,
        player_name=users.get(chars[r.character_id].owner_id), times=r.times, note=r.note, status=r.status,
        result=r.result, decided_at=r.decided_at, txn_summary=txns.get(r.txn_id),
        can_decide=m.is_dm and r.status == "pending",
        can_withdraw=r.status == "pending" and (m.is_dm or chars[r.character_id].owner_id == m.user.id),
    ) for r in reqs]


def _apply(db: Session, req: DowntimeRequest, act: DowntimeActivity | None, user: User, extra_items: list[ItemQty],
           extra_coins: dict[str, int]) -> None:
    """Pay the costs, use up the inputs and hand out the results, all or nothing."""
    chars = lock_characters(db, [req.character_id])
    ch = chars[req.character_id]
    curs = cur_map(db, req.campaign_id)
    for k in extra_coins:
        if k not in curs:
            raise HTTPException(422, f"Unknown currency “{k}”")
    n = req.times
    item_ids = {uuid.UUID(str(x["item_id"])) for x in ((act.inputs or []) + (act.outputs or []) if act else [])}
    item_ids |= {i.item_id for i in extra_items}
    names = {i.id: i.name for i in db.scalars(select(Item).where(Item.id.in_(item_ids)))} if item_ids else {}
    made = [(names.get(uuid.UUID(str(x["item_id"])), "?"), x["quantity"] * n) for x in (act.outputs if act else [])]
    made += [(names.get(i.item_id, "?"), i.quantity) for i in extra_items]
    gained = {k: v * n for k, v in ((act.rewards or {}) if act else {}).items()}
    for k, v in extra_coins.items():
        gained[k] = gained.get(k, 0) + v
    label = req.activity_name + (f" ×{n}" if n > 1 else "")
    txn = EconomyTxn(campaign_id=req.campaign_id, kind=TxnKind.downtime.value, character_id=ch.id, author_id=user.id,
                     summary=f"{label}: " + summary(made, gained))
    w = Writer(db, txn, curs)
    if act:
        for k, v in (act.costs or {}).items():
            if k not in curs:
                raise HTTPException(409, f"This activity costs “{k}”, which the campaign no longer has")
            w.coins(ch.id, curs[k].id, -v * n, f"Spent on {label}")
        for x in act.inputs or []:
            w.item(ch.id, uuid.UUID(str(x["item_id"])), -x["quantity"] * n, f"Used for {label}")
        for x in act.outputs or []:
            w.item(ch.id, uuid.UUID(str(x["item_id"])), x["quantity"] * n, f"From {label}")
    for i in extra_items:
        w.item(ch.id, i.item_id, i.quantity, f"From {label}")
    for k, v in gained.items():
        w.coins(ch.id, curs[k].id, v, f"From {label}")
    w.commit_checks(chars)
    req.txn_id = txn.id


def _load_request(db: Session, req_id: uuid.UUID, user: User) -> tuple[DowntimeRequest, Membership]:
    r = db.get(DowntimeRequest, req_id)
    if r is None:
        raise HTTPException(404, "Request not found")
    m = get_membership(db, r.campaign_id, user)
    ch = db.get(Character, r.character_id)
    if not (m.is_dm or (ch and ch.owner_id == user.id)):
        raise HTTPException(404, "Request not found")
    db.refresh(r, with_for_update=True)
    return r, m


@router.post("/campaigns/{campaign_id}/downtime", response_model=RequestOut, status_code=201)
def request_downtime(campaign_id: uuid.UUID, body: RequestIn, user: CurrentUser, db: DB) -> RequestOut:
    """A player spends downtime. Activities that don't need a DM happen straight away."""
    m = get_membership(db, campaign_id, user)
    act = db.get(DowntimeActivity, body.activity_id)
    if act is None or act.campaign_id != campaign_id or not act.active:
        raise HTTPException(404, "Activity not found")
    ch = db.get(Character, body.character_id)
    if ch is None or ch.campaign_id != campaign_id or not (ch.owner_id == user.id or m.is_dm):
        raise HTTPException(422, "Choose one of your own characters")
    if ch.status != CharacterStatus.active.value:
        raise HTTPException(409, "Only active characters can spend downtime")
    r = DowntimeRequest(campaign_id=campaign_id, activity_id=act.id, activity_name=act.name, character_id=ch.id,
                        requested_by_id=user.id, times=body.times, note=body.note, status="pending")
    db.add(r)
    db.flush()
    if not act.needs_approval:
        _apply(db, r, act, user, [], {})
        r.status, r.decided_at = "done", utcnow()
    else:
        dms = db.scalars(select(CampaignMember.user_id).where(
            CampaignMember.campaign_id == campaign_id, CampaignMember.role.in_((Role.dm.value, Role.admin.value))))
        for uid in dms:
            if uid != user.id:
                notify(db, uid, campaign_id, "downtime.request", f"{ch.name} wants to spend downtime: {act.name}.",
                       f"/c/{campaign_id}/downtime", request_id=r.id)
    audit(db, "downtime.request", actor_id=user.id, campaign_id=campaign_id, target_type="downtime_request",
          target_id=r.id, activity=act.name, character=ch.id, status=r.status)
    done(db, campaign_id)
    return _requests_out(db, [r], m)[0]


@router.get("/campaigns/{campaign_id}/downtime", response_model=list[RequestOut])
def list_requests(campaign_id: uuid.UUID, user: CurrentUser, db: DB, status: str | None = None,
                  character_id: uuid.UUID | None = None) -> list[RequestOut]:
    """DMs see everyone's; players their own characters'."""
    m = get_membership(db, campaign_id, user)
    stmt = select(DowntimeRequest).where(DowntimeRequest.campaign_id == campaign_id)
    if not m.is_dm:
        mine = select(Character.id).where(Character.campaign_id == campaign_id, Character.owner_id == user.id)
        stmt = stmt.where(DowntimeRequest.character_id.in_(mine))
    if status:
        stmt = stmt.where(DowntimeRequest.status == status)
    if character_id:
        stmt = stmt.where(DowntimeRequest.character_id == character_id)
    return _requests_out(db, list(db.scalars(stmt.order_by(DowntimeRequest.created_at.desc()).limit(200))), m)


@router.post("/downtime/{req_id}/decide", response_model=RequestOut)
def decide(req_id: uuid.UUID, body: DecideIn, user: CurrentUser, db: DB) -> RequestOut:
    r, m = _load_request(db, req_id, user)
    require(m, Role.dm)
    if r.status != "pending":
        raise HTTPException(409, "This request has already been decided")
    ch = db.get(Character, r.character_id)
    if body.decision == "approve":
        _check_spec(db, r.campaign_id, {}, body.extra_items, body.extra_coins)
        act = db.get(DowntimeActivity, r.activity_id) if r.activity_id else None
        _apply(db, r, act, user, body.extra_items, body.extra_coins)
        r.status = "done"
        text = f"{ch.name}'s downtime ({r.activity_name}) is done."
    else:
        r.status = "rejected"
        text = f"{ch.name}'s downtime ({r.activity_name}) wasn't approved."
    r.result, r.decided_by_id, r.decided_at = body.result, user.id, utcnow()
    notify(db, ch.owner_id, r.campaign_id, f"downtime.{r.status}", text + (f" {body.result[:200]}" if body.result else ""),
           f"/c/{r.campaign_id}/downtime", request_id=r.id)
    audit(db, f"downtime.{body.decision}", actor_id=user.id, campaign_id=r.campaign_id, target_type="downtime_request",
          target_id=r.id)
    done(db, r.campaign_id)
    return _requests_out(db, [r], m)[0]


@router.delete("/downtime/{req_id}", response_model=RequestOut)
def withdraw(req_id: uuid.UUID, user: CurrentUser, db: DB) -> RequestOut:
    r, m = _load_request(db, req_id, user)
    if r.status != "pending":
        raise HTTPException(409, "Only waiting requests can be withdrawn")
    r.status, r.decided_at = "withdrawn", utcnow()
    done(db, r.campaign_id)
    return _requests_out(db, [r], m)[0]
