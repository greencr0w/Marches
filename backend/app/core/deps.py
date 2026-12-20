import hashlib
import re
import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db, utcnow
from app.core.security import BOT_HEADER, bearer_key, bot_token_ok, read_session
from app.modules.campaigns.models import Campaign, CampaignMember, Role
from app.modules.users.models import User

DB = Annotated[Session, Depends(get_db)]


# What the bot may do on a Discord user's behalf: read, sign up, withdraw, and approve or reject
# signups (the DM's buttons). Everything else, such as roles or settings, needs the web app.
_BOT_WRITES = (
    ("POST", re.compile(r"^/api/adventures/[0-9a-f-]{36}/signups$")),
    ("DELETE", re.compile(r"^/api/signups/[0-9a-f-]{36}$")),
    ("POST", re.compile(r"^/api/signups/[0-9a-f-]{36}/decide$")),
)


def _bot_user(request: Request, db: Session) -> User | None:
    discord_id = request.headers.get(BOT_HEADER, "")
    if not discord_id.isdigit():
        return None
    path = request.url.path
    if path.startswith(("/api/auth", "/api/bot")):
        return None
    if request.method != "GET" and not any(m == request.method and r.match(path) for m, r in _BOT_WRITES):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Do this in Marches itself: " + get_settings().public_url)
    user = db.scalar(select(User).where(User.discord_id == discord_id))
    if user is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Marches doesn't know your Discord account yet. Sign in at "
            f"{get_settings().public_url} and choose Link Discord on the dashboard (or sign in with Discord).",
        )
    return user


# What an API key with the "rewards" scope may write: awards after a session, single ledger entries
# and corrections. Everything else an API key does is reading.
_REWARD_WRITES = (
    ("POST", re.compile(r"^/api/adventures/[0-9a-f-]{36}/rewards$")),
    ("POST", re.compile(r"^/api/characters/[0-9a-f-]{36}/ledger$")),
    ("POST", re.compile(r"^/api/ledger/[0-9a-f-]{36}/correct$")),
)
# Account-level routes an API key can't use: sign-in, the bot, the member's own alerts, and the list
# of every campaign they belong to (a key is for one campaign), and managing keys.
_KEY_BLOCKED = re.compile(
    r"^/api/(auth|bot|notifications)(/|$)|^/api/campaigns/?$|^/api/campaigns/join$|/api-keys(/|$)|^/api/me/calendar"
)


def hash_key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _api_key_user(request: Request, db: Session, token: str) -> User:
    from app.modules.apikeys.models import ApiKey

    key = db.scalar(select(ApiKey).where(ApiKey.token_hash == hash_key(token)))
    now = utcnow()
    if key is None or key.revoked_at is not None or (key.expires_at is not None and key.expires_at <= now):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid, expired or revoked API key")
    path = request.url.path
    if _KEY_BLOCKED.search(path) or not path.startswith("/api/"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "API keys can't use this. Sign in to Marches instead.")
    if request.method not in ("GET", "HEAD"):
        allowed = "rewards" in (key.scopes or []) and any(
            m == request.method and r.match(path) for m, r in _REWARD_WRITES
        )
        if not allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "This API key can only read")
    user = db.get(User, key.user_id)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid, expired or revoked API key")
    if key.last_used_at is None or now - key.last_used_at > timedelta(minutes=1):
        key.last_used_at = now
        db.commit()
    # Read by get_membership: a key only ever opens its own campaign.
    user.api_key_campaign_id = key.campaign_id
    return user


def user_from_request(request: Request, db: Session) -> User | None:
    token = bearer_key(request)
    if token is not None:
        return _api_key_user(request, db, token)
    if bot_token_ok(request):
        return _bot_user(request, db)
    sess = read_session(request)
    if sess is None:
        return None
    user = db.get(User, sess[0])
    if user is None or user.session_version != sess[1]:
        return None
    return user


def get_current_user(request: Request, db: DB) -> User:
    user = user_from_request(request, db)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


class Membership:
    """The caller's standing in one campaign. Superusers act as campaign admins everywhere."""

    def __init__(self, campaign: Campaign, user: User, role: Role):
        self.campaign = campaign
        self.user = user
        self.role = role

    @property
    def is_dm(self) -> bool:
        return self.role.rank >= Role.dm.rank

    @property
    def is_admin(self) -> bool:
        return self.role is Role.admin


def get_membership(db: Session, campaign_id: uuid.UUID, user: User) -> Membership:
    campaign = db.get(Campaign, campaign_id)
    key_campaign = getattr(user, "api_key_campaign_id", None)
    # 404 for non-members too, so campaign ids can't be probed.
    if campaign is None or (key_campaign is not None and key_campaign != campaign_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Campaign not found")
    member = (
        db.query(CampaignMember).filter_by(campaign_id=campaign_id, user_id=user.id).one_or_none()
    )
    if member is not None:
        return Membership(campaign, user, Role(member.role))
    if user.is_superuser:
        return Membership(campaign, user, Role.admin)
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Campaign not found")


def require(m: Membership, role: Role) -> None:
    if m.role.rank < role.rank:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires {role.value} role")
