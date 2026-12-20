"""Downtime activities and crafting: players ask, costs come off the ledger and inventory, and
results go on in one economy transaction (which a DM can reverse as a whole)."""

import uuid
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, Membership, get_membership, require
from app.modules.campaigns.models import CampaignMember, Role
from app.modules.characters.models import Character, CharacterStatus
from app.modules.downtime.models import DowntimeActivity, DowntimeRequest, Tradesman
from app.modules.downtime.presets import PRESETS
from app.modules.economy.models import EconomyTxn, Item, TxnKind
from app.modules.economy.router import cur_map, done, summary
from app.modules.economy.service import Writer, lock_characters
from app.modules.hubs.models import Hub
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
    tradesman_id: uuid.UUID | None = None
    cooldown_days: int = Field(0, ge=0, le=365)


class ActivityPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    description: str | None = Field(None, max_length=5000)
    costs: dict[str, int] | None = None
    inputs: list[ItemQty] | None = Field(None, max_length=20)
    outputs: list[ItemQty] | None = Field(None, max_length=20)
    rewards: dict[str, int] | None = None
    needs_approval: bool | None = None
    active: bool | None = None
    tradesman_id: uuid.UUID | None = None  # send null to make it available anywhere
    cooldown_days: int | None = Field(None, ge=0, le=365)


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
    tradesman_id: uuid.UUID | None = None
    tradesman_name: str | None = None
    trade: str | None = None
    hub_id: uuid.UUID | None = None
    hub_name: str | None = None
    cooldown_days: int = 0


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
    tids = {a.tradesman_id for a in acts if a.tradesman_id}
    trades = {t.id: t for t in db.scalars(select(Tradesman).where(Tradesman.id.in_(tids)))} if tids else {}
    hubs = {h.id: h.name for h in db.scalars(select(Hub).where(Hub.id.in_({t.hub_id for t in trades.values()})))} \
        if trades else {}
    ids = {uuid.UUID(str(x["item_id"])) for a in acts for x in (a.inputs or []) + (a.outputs or [])}
    names = {i.id: i.name for i in db.scalars(select(Item).where(Item.id.in_(ids)))} if ids else {}

    def lines(xs):
        return [ItemLine(item_id=x["item_id"], name=names.get(uuid.UUID(str(x["item_id"])), "?"), quantity=x["quantity"])
                for x in xs or []]

    return [ActivityOut(id=a.id, name=a.name, description=a.description, kind=a.kind, costs=a.costs or {},
                        inputs=lines(a.inputs), outputs=lines(a.outputs), rewards=a.rewards or {},
                        needs_approval=a.needs_approval, active=a.active, cooldown_days=a.cooldown_days or 0,
                        **_where(trades.get(a.tradesman_id), hubs)) for a in acts]


def _where(t: Tradesman | None, hubs: dict) -> dict:
    if t is None:
        return {}
    return {"tradesman_id": t.id, "tradesman_name": t.name, "trade": t.trade, "hub_id": t.hub_id,
            "hub_name": hubs.get(t.hub_id)}


def _check_tradesman(db: Session, campaign_id: uuid.UUID, tid: uuid.UUID | None) -> None:
    if tid and ((t := db.get(Tradesman, tid)) is None or t.campaign_id != campaign_id):
        raise HTTPException(422, "Unknown tradesman")


def _dump(items: list[ItemQty]) -> list[dict]:
    return [{"item_id": str(i.item_id), "quantity": i.quantity} for i in items]


@router.get("/campaigns/{campaign_id}/downtime-activities", response_model=list[ActivityOut])
def list_activities(campaign_id: uuid.UUID, user: CurrentUser, db: DB, include_inactive: bool = False) -> list[ActivityOut]:
    m = get_membership(db, campaign_id, user)
    stmt = select(DowntimeActivity).where(DowntimeActivity.campaign_id == campaign_id)
    if not (include_inactive and m.is_dm):
        stmt = stmt.where(DowntimeActivity.active.is_(True))
    if not m.is_dm:
        # A tradesman's work only shows once their hub is discovered, and while they are active.
        open_trades = select(Tradesman.id).join(Hub, Hub.id == Tradesman.hub_id).where(
            Tradesman.active.is_(True), Hub.discovered_at.is_not(None))
        stmt = stmt.where(or_(DowntimeActivity.tradesman_id.is_(None), DowntimeActivity.tradesman_id.in_(open_trades)))
    return _activities_out(db, list(db.scalars(stmt.order_by(DowntimeActivity.kind, DowntimeActivity.name))))


@router.post("/campaigns/{campaign_id}/downtime-activities", response_model=ActivityOut, status_code=201)
def create_activity(campaign_id: uuid.UUID, body: ActivityIn, user: CurrentUser, db: DB) -> ActivityOut:
    m = get_membership(db, campaign_id, user)
    require(m, Role.dm)
    _check_spec(db, campaign_id, body.costs, body.inputs + body.outputs, body.rewards)
    if body.kind == "craft" and not body.outputs:
        raise HTTPException(422, "A recipe needs something it makes")
    _check_tradesman(db, campaign_id, body.tradesman_id)
    a = DowntimeActivity(campaign_id=campaign_id, name=body.name, description=body.description, kind=body.kind,
                         costs=body.costs, inputs=_dump(body.inputs), outputs=_dump(body.outputs), rewards=body.rewards,
                         needs_approval=body.needs_approval, active=body.active, tradesman_id=body.tradesman_id,
                         cooldown_days=body.cooldown_days)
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
    if "tradesman_id" in body.model_fields_set:
        _check_tradesman(db, a.campaign_id, body.tradesman_id)
        ch["tradesman_id"] = body.tradesman_id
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
    if act.tradesman_id:
        t = db.get(Tradesman, act.tradesman_id)
        hub = db.get(Hub, t.hub_id)
        if not t.active or (hub.discovered_at is None and not m.is_dm):
            raise HTTPException(404, "Activity not found")
        if ch.location_hub_id != t.hub_id:
            raise HTTPException(409, f"{ch.name} needs to be staying in {hub.name} to work with {t.name}")
    if act.cooldown_days:
        last = db.scalar(select(func.max(DowntimeRequest.created_at)).where(
            DowntimeRequest.character_id == ch.id, DowntimeRequest.activity_id == act.id,
            DowntimeRequest.status.in_(("pending", "done"))))
        if last and utcnow() - last < timedelta(days=act.cooldown_days):
            again = last + timedelta(days=act.cooldown_days)
            raise HTTPException(409, f"{ch.name} can do this again from {again:%d %b}")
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


# ---- tradesmen ----------------------------------------------------------------------------------


class TradesmanIn(BaseModel):
    hub_id: uuid.UUID
    name: str = Field(min_length=1, max_length=120)
    trade: str = Field("", max_length=60)
    description: str = Field("", max_length=5000)
    wiki_page_id: uuid.UUID | None = None
    active: bool = True
    # Start with a ready-made set of activities (see GET /tradesman-presets).
    preset: str | None = None


class TradesmanPatch(BaseModel):
    hub_id: uuid.UUID | None = None
    name: str | None = Field(None, min_length=1, max_length=120)
    trade: str | None = Field(None, max_length=60)
    description: str | None = Field(None, max_length=5000)
    active: bool | None = None


class TradesmanOut(BaseModel):
    id: uuid.UUID
    hub_id: uuid.UUID
    hub_name: str
    name: str
    trade: str
    description: str
    wiki_page_id: uuid.UUID | None
    active: bool


class PresetOut(BaseModel):
    key: str
    trade: str
    description: str
    activities: list[str]


def _trades_out(db: Session, ts: list[Tradesman]) -> list[TradesmanOut]:
    hubs = {h.id: h.name for h in db.scalars(select(Hub).where(Hub.id.in_({t.hub_id for t in ts})))} if ts else {}
    return [TradesmanOut(id=t.id, hub_id=t.hub_id, hub_name=hubs.get(t.hub_id, "?"), name=t.name, trade=t.trade,
                         description=t.description, wiki_page_id=t.wiki_page_id, active=t.active) for t in ts]


def _check_hub(db: Session, campaign_id: uuid.UUID, hub_id: uuid.UUID) -> None:
    if (h := db.get(Hub, hub_id)) is None or h.campaign_id != campaign_id:
        raise HTTPException(422, "Unknown hub")


@router.get("/tradesman-presets", response_model=list[PresetOut])
def list_presets(user: CurrentUser) -> list[PresetOut]:
    return [PresetOut(key=k, trade=p["trade"], description=p["description"], activities=[a[0] for a in p["activities"]])
            for k, p in PRESETS.items()]


@router.get("/campaigns/{campaign_id}/tradesmen", response_model=list[TradesmanOut])
def list_tradesmen(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> list[TradesmanOut]:
    """Players see active tradesmen in discovered hubs."""
    m = get_membership(db, campaign_id, user)
    stmt = select(Tradesman).where(Tradesman.campaign_id == campaign_id)
    if not m.is_dm:
        stmt = stmt.join(Hub, Hub.id == Tradesman.hub_id).where(Tradesman.active.is_(True), Hub.discovered_at.is_not(None))
    return _trades_out(db, list(db.scalars(stmt.order_by(Tradesman.name))))


@router.post("/campaigns/{campaign_id}/tradesmen", response_model=TradesmanOut, status_code=201)
def create_tradesman(campaign_id: uuid.UUID, body: TradesmanIn, user: CurrentUser, db: DB) -> TradesmanOut:
    m = get_membership(db, campaign_id, user)
    require(m, Role.dm)
    _check_hub(db, campaign_id, body.hub_id)
    preset = PRESETS.get(body.preset) if body.preset else None
    if body.preset and preset is None:
        raise HTTPException(422, "Unknown preset")
    t = Tradesman(campaign_id=campaign_id, hub_id=body.hub_id, name=body.name,
                  trade=body.trade or (preset["trade"] if preset else ""),
                  description=body.description or (preset["description"] if preset else ""),
                  wiki_page_id=body.wiki_page_id, active=body.active)
    db.add(t)
    db.flush()
    curs = cur_map(db, campaign_id)
    for name, desc, costs, cooldown in (preset or {}).get("activities", []):
        db.add(DowntimeActivity(campaign_id=campaign_id, name=name, description=desc, kind="activity",
                                costs={k: v for k, v in costs.items() if k in curs}, inputs=[], outputs=[],
                                rewards={}, needs_approval=True, active=True, tradesman_id=t.id,
                                cooldown_days=cooldown))
    audit(db, "downtime.tradesman_create", actor_id=user.id, campaign_id=campaign_id, target_type="tradesman",
          target_id=t.id, name=t.name, preset=body.preset)
    db.commit()
    return _trades_out(db, [t])[0]


def _tradesman(db: Session, tid: uuid.UUID, user: User) -> Tradesman:
    t = db.get(Tradesman, tid)
    if t is None:
        raise HTTPException(404, "Tradesman not found")
    require(get_membership(db, t.campaign_id, user), Role.dm)
    return t


@router.patch("/tradesmen/{tradesman_id}", response_model=TradesmanOut)
def update_tradesman(tradesman_id: uuid.UUID, body: TradesmanPatch, user: CurrentUser, db: DB) -> TradesmanOut:
    t = _tradesman(db, tradesman_id, user)
    ch = body.model_dump(exclude_unset=True, exclude_none=True)
    if "hub_id" in ch:
        _check_hub(db, t.campaign_id, ch["hub_id"])
    for k, v in ch.items():
        setattr(t, k, v)
    audit(db, "downtime.tradesman_update", actor_id=user.id, campaign_id=t.campaign_id, target_type="tradesman",
          target_id=t.id, fields=sorted(ch))
    db.commit()
    return _trades_out(db, [t])[0]


@router.delete("/tradesmen/{tradesman_id}", status_code=204)
def delete_tradesman(tradesman_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    """Their activities go too; past requests keep the activity's name."""
    t = _tradesman(db, tradesman_id, user)
    audit(db, "downtime.tradesman_delete", actor_id=user.id, campaign_id=t.campaign_id, target_type="tradesman",
          target_id=t.id, name=t.name)
    db.delete(t)
    db.commit()
