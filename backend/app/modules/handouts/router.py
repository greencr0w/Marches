"""Handouts: what a DM gives the party (a letter, a torn map, a portrait of the villain).
Players see a handout once it is released and one of their characters has it."""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, Membership, get_membership, require
from app.modules.adventures.models import Adventure, Signup, SignupStatus
from app.modules.campaigns.models import CampaignMember, Role
from app.modules.characters.models import Character
from app.modules.handouts.models import Handout, HandoutRecipient
from app.modules.media.models import MediaFile
from app.modules.media.router import save_upload
from app.modules.media.schemas import MediaOut
from app.modules.notifications.service import notify
from app.modules.users.models import User

router = APIRouter(tags=["handouts"])

Audience = Literal["party", "characters", "everyone"]
PARTY = (SignupStatus.confirmed.value, SignupStatus.attended.value)


class HandoutIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    body: str = Field("", max_length=50_000)
    image_id: uuid.UUID | None = None
    adventure_id: uuid.UUID | None = None
    audience: Audience = "party"
    character_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    release: bool = False


class HandoutOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    title: str
    body: str
    image_id: uuid.UUID | None
    adventure_id: uuid.UUID | None
    adventure_title: str | None
    audience: str
    character_ids: list[uuid.UUID]
    character_names: list[str]
    released_at: datetime | None
    can_edit: bool


def can_see_image(db: Session, mf: MediaFile, user: User) -> bool:
    """A handout picture: players may fetch it once a released handout they have uses it."""
    for h in db.scalars(select(Handout).where(Handout.image_id == mf.id, Handout.released_at.is_not(None))):
        if h.audience == "everyone" or db.scalar(
            select(HandoutRecipient.character_id).join(Character, Character.id == HandoutRecipient.character_id)
            .where(HandoutRecipient.handout_id == h.id, Character.owner_id == user.id).limit(1)
        ):
            return True
    return False


def _out(db: Session, hs: list[Handout], m: Membership) -> list[HandoutOut]:
    ids = [h.id for h in hs]
    rec: dict[uuid.UUID, list[Character]] = {i: [] for i in ids}
    if ids:
        for r, ch in db.execute(select(HandoutRecipient, Character).join(Character, Character.id == HandoutRecipient.character_id)
                                .where(HandoutRecipient.handout_id.in_(ids)).order_by(Character.name)):
            rec[r.handout_id].append(ch)
    advs = {a.id: a.title for a in db.scalars(select(Adventure).where(
        Adventure.id.in_({h.adventure_id for h in hs if h.adventure_id})))}
    return [HandoutOut(id=h.id, created_at=h.created_at, title=h.title, body=h.body, image_id=h.image_id,
                       adventure_id=h.adventure_id, adventure_title=advs.get(h.adventure_id), audience=h.audience,
                       character_ids=[c.id for c in rec[h.id]], character_names=[c.name for c in rec[h.id]],
                       released_at=h.released_at, can_edit=m.is_dm) for h in hs]


def _check(db: Session, campaign_id: uuid.UUID, body: HandoutIn) -> list[uuid.UUID]:
    if body.adventure_id and ((a := db.get(Adventure, body.adventure_id)) is None or a.campaign_id != campaign_id):
        raise HTTPException(422, "Unknown adventure")
    if body.audience == "party" and not body.adventure_id:
        raise HTTPException(422, "Choose the adventure whose party gets it")
    if body.image_id and ((mf := db.get(MediaFile, body.image_id)) is None or mf.campaign_id != campaign_id):
        raise HTTPException(422, "Unknown picture")
    ids = list(dict.fromkeys(body.character_ids)) if body.audience == "characters" else []
    if body.audience == "characters":
        if not ids:
            raise HTTPException(422, "Choose who gets it")
        found = set(db.scalars(select(Character.id).where(Character.id.in_(ids), Character.campaign_id == campaign_id)))
        if found != set(ids):
            raise HTTPException(422, "Unknown character")
    return ids


def _set_recipients(db: Session, h: Handout, ids: list[uuid.UUID]) -> None:
    db.query(HandoutRecipient).filter(HandoutRecipient.handout_id == h.id).delete()
    for cid in ids:
        db.add(HandoutRecipient(handout_id=h.id, character_id=cid))


def _release(db: Session, h: Handout) -> None:
    """Give it out. A party handout goes to whoever is confirmed on the adventure right now."""
    if h.audience == "party":
        party = list(db.scalars(select(Signup.character_id).where(
            Signup.adventure_id == h.adventure_id, Signup.status.in_(PARTY))))
        if not party:
            raise HTTPException(409, "Nobody is confirmed on this adventure yet")
        _set_recipients(db, h, party)
    db.flush()
    h.released_at = utcnow()
    link = f"/c/{h.campaign_id}/adventures/{h.adventure_id}" if h.adventure_id else f"/c/{h.campaign_id}/catchup"
    if h.audience == "everyone":
        users = set(db.scalars(select(CampaignMember.user_id).where(CampaignMember.campaign_id == h.campaign_id,
                                                                    CampaignMember.role == Role.player.value)))
    else:
        users = set(db.scalars(select(Character.owner_id).join(HandoutRecipient, HandoutRecipient.character_id == Character.id)
                               .where(HandoutRecipient.handout_id == h.id)))
    for uid in users - {None}:
        notify(db, uid, h.campaign_id, "handout.released", f"You have a new handout: {h.title}.", link, handout_id=h.id)


@router.post("/campaigns/{campaign_id}/media/handouts", response_model=MediaOut, status_code=201)
async def upload_handout_image(campaign_id: uuid.UUID, file: UploadFile, user: CurrentUser, db: DB) -> MediaFile:
    """A picture for a handout. Players can fetch it once a handout they have is released."""
    require(get_membership(db, campaign_id, user), Role.dm)
    return await save_upload(db, campaign_id, user.id, file, "handout")


@router.get("/campaigns/{campaign_id}/handouts", response_model=list[HandoutOut])
def list_handouts(campaign_id: uuid.UUID, user: CurrentUser, db: DB, adventure_id: uuid.UUID | None = None,
                  character_id: uuid.UUID | None = None) -> list[HandoutOut]:
    m = get_membership(db, campaign_id, user)
    stmt = select(Handout).where(Handout.campaign_id == campaign_id)
    if adventure_id:
        stmt = stmt.where(Handout.adventure_id == adventure_id)
    if character_id:
        stmt = stmt.where(Handout.id.in_(select(HandoutRecipient.handout_id).where(
            HandoutRecipient.character_id == character_id)) | (Handout.audience == "everyone"))
    if not m.is_dm:
        mine = select(HandoutRecipient.handout_id).join(Character, Character.id == HandoutRecipient.character_id) \
            .where(Character.owner_id == user.id)
        stmt = stmt.where(Handout.released_at.is_not(None), Handout.id.in_(mine) | (Handout.audience == "everyone"))
    return _out(db, list(db.scalars(stmt.order_by(Handout.created_at.desc()).limit(200))), m)


@router.post("/campaigns/{campaign_id}/handouts", response_model=HandoutOut, status_code=201)
def create_handout(campaign_id: uuid.UUID, body: HandoutIn, user: CurrentUser, db: DB) -> HandoutOut:
    m = get_membership(db, campaign_id, user)
    require(m, Role.dm)
    ids = _check(db, campaign_id, body)
    h = Handout(campaign_id=campaign_id, adventure_id=body.adventure_id, title=body.title, body=body.body,
                image_id=body.image_id, audience=body.audience, created_by_id=user.id)
    db.add(h)
    db.flush()
    _set_recipients(db, h, ids)
    if body.release:
        _release(db, h)
    audit(db, "handout.create", actor_id=user.id, campaign_id=campaign_id, target_type="handout", target_id=h.id,
          released=bool(h.released_at))
    db.commit()
    return _out(db, [h], m)[0]


def _load(db: Session, handout_id: uuid.UUID, user: User) -> tuple[Handout, Membership]:
    h = db.get(Handout, handout_id)
    if h is None:
        raise HTTPException(404, "Handout not found")
    m = get_membership(db, h.campaign_id, user)
    require(m, Role.dm)
    return h, m


@router.put("/handouts/{handout_id}", response_model=HandoutOut)
def update_handout(handout_id: uuid.UUID, body: HandoutIn, user: CurrentUser, db: DB) -> HandoutOut:
    """Edit it. Once released, a party handout keeps the characters it went to."""
    h, m = _load(db, handout_id, user)
    ids = _check(db, h.campaign_id, body)
    if h.released_at and body.audience == "party" and h.audience == "party":
        ids = None
    h.title, h.body, h.image_id, h.adventure_id, h.audience = body.title, body.body, body.image_id, body.adventure_id, \
        body.audience
    if ids is not None:
        _set_recipients(db, h, ids)
    if body.release and not h.released_at:
        _release(db, h)
    audit(db, "handout.update", actor_id=user.id, campaign_id=h.campaign_id, target_type="handout", target_id=h.id)
    db.commit()
    return _out(db, [h], m)[0]


@router.post("/handouts/{handout_id}/release", response_model=HandoutOut)
def release_handout(handout_id: uuid.UUID, user: CurrentUser, db: DB) -> HandoutOut:
    h, m = _load(db, handout_id, user)
    if h.released_at:
        raise HTTPException(409, "Already given out")
    _release(db, h)
    audit(db, "handout.release", actor_id=user.id, campaign_id=h.campaign_id, target_type="handout", target_id=h.id)
    db.commit()
    return _out(db, [h], m)[0]


@router.delete("/handouts/{handout_id}", status_code=204)
def delete_handout(handout_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    h, _ = _load(db, handout_id, user)
    audit(db, "handout.delete", actor_id=user.id, campaign_id=h.campaign_id, target_type="handout", target_id=h.id,
          title=h.title)
    db.delete(h)
    db.commit()
