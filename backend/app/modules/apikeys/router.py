"""API keys: let an outside tool (a spreadsheet, a stats bot, a script that awards XP) use the
Marches API as one member, in one campaign. Keys see what their member sees; they only write with
the "rewards" scope, and then only rewards. See docs/api.md."""

import secrets
import uuid
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, get_membership, hash_key
from app.core.security import API_KEY_PREFIX
from app.modules.apikeys.models import ApiKey
from app.modules.users.models import User

router = APIRouter(tags=["api-keys"])

MAX_LIVE_KEYS = 10


class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    scopes: list[Literal["read", "rewards"]] = Field(default_factory=lambda: ["read"], min_length=1)
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class KeyOut(BaseModel):
    id: uuid.UUID
    campaign_id: uuid.UUID
    name: str
    prefix: str
    scopes: list[str]
    owner_name: str | None
    mine: bool
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None


class NewKeyOut(KeyOut):
    token: str  # shown once


def _out(k: ApiKey, user: User, names: dict) -> KeyOut:
    return KeyOut(id=k.id, campaign_id=k.campaign_id, name=k.name, prefix=k.prefix, scopes=k.scopes,
                  owner_name=names.get(k.user_id), mine=k.user_id == user.id, created_at=k.created_at,
                  expires_at=k.expires_at, last_used_at=k.last_used_at, revoked_at=k.revoked_at)


@router.get("/campaigns/{campaign_id}/api-keys", response_model=list[KeyOut])
def list_keys(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> list[KeyOut]:
    """Your own keys. Admins see every member's keys, so they can revoke them."""
    m = get_membership(db, campaign_id, user)
    stmt = select(ApiKey).where(ApiKey.campaign_id == campaign_id)
    if not m.is_admin:
        stmt = stmt.where(ApiKey.user_id == user.id)
    keys = list(db.scalars(stmt.order_by(ApiKey.revoked_at.is_not(None), ApiKey.created_at.desc())))
    ids = {k.user_id for k in keys}
    names = {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
    return [_out(k, user, names) for k in keys]


@router.post("/campaigns/{campaign_id}/api-keys", response_model=NewKeyOut, status_code=201)
def create_key(campaign_id: uuid.UUID, body: KeyIn, user: CurrentUser, db: DB) -> NewKeyOut:
    m = get_membership(db, campaign_id, user)
    scopes = sorted(set(body.scopes) | {"read"})
    if "rewards" in scopes and not m.is_dm:
        raise HTTPException(403, "Only DMs can make keys that award rewards")
    live = db.scalars(select(ApiKey.id).where(
        ApiKey.campaign_id == campaign_id, ApiKey.user_id == user.id, ApiKey.revoked_at.is_(None),
    )).all()
    if len(live) >= MAX_LIVE_KEYS:
        raise HTTPException(409, f"You already have {MAX_LIVE_KEYS} keys here. Revoke one first.")
    token = API_KEY_PREFIX + secrets.token_urlsafe(32)
    key = ApiKey(
        campaign_id=campaign_id, user_id=user.id, name=body.name.strip(), prefix=token[:10],
        token_hash=hash_key(token), scopes=scopes,
        expires_at=utcnow() + timedelta(days=body.expires_in_days) if body.expires_in_days else None,
    )
    db.add(key)
    db.flush()
    audit(db, "api_key.create", actor_id=user.id, campaign_id=campaign_id, target_type="api_key",
          target_id=key.id, name=key.name, scopes=scopes)
    db.commit()
    return NewKeyOut(**_out(key, user, {user.id: user.display_name}).model_dump(), token=token)


@router.delete("/api-keys/{key_id}", response_model=KeyOut)
def revoke_key(key_id: uuid.UUID, user: CurrentUser, db: DB) -> KeyOut:
    key = db.get(ApiKey, key_id)
    if key is None:
        raise HTTPException(404, "Key not found")
    m = get_membership(db, key.campaign_id, user)
    if key.user_id != user.id and not m.is_admin:
        raise HTTPException(404, "Key not found")
    if key.revoked_at is None:
        key.revoked_at = utcnow()
        audit(db, "api_key.revoke", actor_id=user.id, campaign_id=key.campaign_id, target_type="api_key",
              target_id=key.id, name=key.name)
        db.commit()
    owner = db.get(User, key.user_id)
    return _out(key, user, {key.user_id: owner.display_name if owner else None})
