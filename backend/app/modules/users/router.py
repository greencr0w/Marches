import secrets
from datetime import timedelta
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser
from app.core.passwords import DUMMY_HASH, check_strength, hash_password, verify_password
from app.core.security import (
    check_state,
    clear_session,
    ensure_csrf_cookie,
    issue_session,
    sign_state,
)
from app.modules.users.models import User
from app.modules.users.schemas import UserOut

router = APIRouter(prefix="/auth", tags=["auth"])

DISCORD_AUTHORIZE = "https://discord.com/oauth2/authorize"
DISCORD_TOKEN = "https://discord.com/api/oauth2/token"
DISCORD_ME = "https://discord.com/api/users/@me"
STATE_COOKIE = "marches_oauth_state"


class AuthConfig(BaseModel):
    discord_enabled: bool
    dev_login: bool
    password_login: bool


@router.get("/config", response_model=AuthConfig)
def auth_config(request: Request, response: Response, db: DB) -> AuthConfig:
    ensure_csrf_cookie(request, response)
    s = get_settings()
    has_local = db.scalar(select(User.id).where(User.password_hash.is_not(None)).limit(1)) is not None
    return AuthConfig(
        discord_enabled=bool(s.discord_client_id and s.discord_client_secret),
        dev_login=s.dev_login,
        password_login=has_local,
    )


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> User:
    return user


@router.post("/logout", status_code=204)
def logout(response: Response) -> None:
    clear_session(response)


def _first_user_becomes_superuser(db: Session, user: User) -> None:
    if db.scalar(select(func.count()).select_from(User)) == 1:
        user.is_superuser = True


def _avatar(d: dict) -> str | None:
    if d.get("avatar"):
        return f"https://cdn.discordapp.com/avatars/{d['id']}/{d['avatar']}.png?size=128"
    return None


@router.get("/discord/login")
def discord_login() -> RedirectResponse:
    s = get_settings()
    if not s.discord_client_id:
        raise HTTPException(404, "Discord sign-in is not configured")
    nonce = secrets.token_urlsafe(24)
    params = {
        "client_id": s.discord_client_id,
        "redirect_uri": s.discord_redirect_uri,
        "response_type": "code",
        "scope": "identify",
        "state": nonce,
    }
    resp = RedirectResponse(f"{DISCORD_AUTHORIZE}?{urlencode(params)}", status_code=302)
    resp.set_cookie(
        STATE_COOKIE, sign_state(nonce), max_age=600, httponly=True, secure=s.secure_cookies, samesite="lax"
    )
    return resp


@router.get("/discord/callback")
def discord_callback(request: Request, db: DB, code: str = "", state: str = "") -> RedirectResponse:
    s = get_settings()
    expected = check_state(request.cookies.get(STATE_COOKIE, ""))
    if not code or not state or expected is None or not secrets.compare_digest(expected, state):
        raise HTTPException(400, "Sign-in expired or was tampered with. Please try again.")
    try:
        with httpx.Client(timeout=10) as client:
            tok = client.post(
                DISCORD_TOKEN,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": s.discord_redirect_uri,
                },
                auth=(s.discord_client_id, s.discord_client_secret),
            )
            tok.raise_for_status()
            profile = client.get(
                DISCORD_ME, headers={"Authorization": f"Bearer {tok.json()['access_token']}"}
            )
            profile.raise_for_status()
            d = profile.json()
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Discord did not accept the sign-in") from exc

    user = db.scalar(select(User).where(User.discord_id == d["id"]))
    if user is None:
        user = User(discord_id=d["id"], username=d["username"], display_name=d.get("global_name") or d["username"])
        db.add(user)
        db.flush()
        _first_user_becomes_superuser(db, user)
        audit(db, "user.create", actor_id=user.id, target_type="user", target_id=user.id, via="discord")
    user.username = d["username"]
    user.avatar_url = _avatar(d)
    db.commit()

    resp = RedirectResponse(s.public_url.rstrip("/") + "/", status_code=302)
    resp.delete_cookie(STATE_COOKIE)
    issue_session(resp, user.id, user.session_version)
    return resp


class DevLoginIn(BaseModel):
    username: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_. -]+$")


@router.post("/dev-login", response_model=UserOut)
def dev_login(body: DevLoginIn, response: Response, db: DB) -> User:
    if not get_settings().dev_login:
        raise HTTPException(404, "Not found")
    name = body.username.strip()
    user = db.scalar(
        select(User).where(User.discord_id.is_(None), User.password_hash.is_(None), User.username == name)
    )
    if user is None:
        user = User(username=name, display_name=name)
        db.add(user)
        db.flush()
        _first_user_becomes_superuser(db, user)
        audit(db, "user.create", actor_id=user.id, target_type="user", target_id=user.id, via="dev-login")
        db.commit()
    issue_session(response, user.id, user.session_version)
    return user


MAX_FAILURES = 5
LOCKOUT = timedelta(minutes=15)


class PasswordLoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1000)


@router.post("/login", response_model=UserOut)
def password_login(body: PasswordLoginIn, response: Response, db: DB) -> User:
    """Sign-in for local accounts (e.g. a site admin who never uses Discord).
    Locks the account for 15 minutes after 5 wrong passwords."""
    bad = HTTPException(401, "Wrong username or password")
    user = db.scalar(select(User).where(User.username == body.username, User.password_hash.is_not(None)))
    if user is None:
        verify_password(body.password, DUMMY_HASH)
        raise bad
    now = utcnow()
    if user.locked_until and user.locked_until > now:
        raise HTTPException(429, "Too many wrong passwords. Try again in a few minutes.")
    if not verify_password(body.password, user.password_hash or ""):
        user.failed_logins += 1
        if user.failed_logins >= MAX_FAILURES:
            user.failed_logins, user.locked_until = 0, now + LOCKOUT
            audit(db, "user.locked", actor_id=None, target_type="user", target_id=user.id)
        db.commit()
        raise bad
    user.failed_logins, user.locked_until = 0, None
    audit(db, "user.login", actor_id=user.id, target_type="user", target_id=user.id, via="password")
    db.commit()
    issue_session(response, user.id, user.session_version)
    return user


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=1000)
    new_password: str = Field(min_length=1, max_length=1000)


@router.post("/password", status_code=204)
def change_password(body: PasswordChangeIn, user: CurrentUser, response: Response, db: DB) -> None:
    if not user.password_hash:
        raise HTTPException(400, "This account signs in with Discord and has no password")
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(403, "Current password is wrong")
    if problem := check_strength(body.new_password):
        raise HTTPException(422, problem)
    user.password_hash = hash_password(body.new_password)
    user.session_version += 1  # signs out other sessions
    audit(db, "user.password.change", actor_id=user.id, target_type="user", target_id=user.id)
    db.commit()
    issue_session(response, user.id, user.session_version)
