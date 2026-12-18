import logging
import secrets
import threading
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
from app.core.deps import DB, CurrentUser, user_from_request
from app.core.events import _client as _redis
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
def logout(request: Request, response: Response, db: DB, everywhere: bool = False) -> None:
    """Sign out here. With everywhere=true, also invalidate every other session cookie (other
    devices, or a cookie that may have been copied)."""
    if everywhere:
        user = user_from_request(request, db)
        if user is not None:
            user.session_version += 1
            audit(db, "user.logout.everywhere", actor_id=user.id, target_type="user", target_id=user.id)
            db.commit()
    clear_session(response)


def _first_user_becomes_superuser(db: Session, user: User) -> None:
    if db.scalar(select(func.count()).select_from(User)) == 1:
        user.is_superuser = True


def _avatar(d: dict) -> str | None:
    if d.get("avatar"):
        return f"https://cdn.discordapp.com/avatars/{d['id']}/{d['avatar']}.png?size=128"
    return None


def _discord_redirect(state_value: str, nonce: str) -> RedirectResponse:
    s = get_settings()
    params = {
        "client_id": s.discord_client_id,
        "redirect_uri": s.discord_redirect_uri,
        "response_type": "code",
        "scope": "identify",
        "state": nonce,
    }
    resp = RedirectResponse(f"{DISCORD_AUTHORIZE}?{urlencode(params)}", status_code=302)
    resp.set_cookie(
        STATE_COOKIE, sign_state(state_value), max_age=600, httponly=True, secure=s.secure_cookies, samesite="lax"
    )
    return resp


@router.get("/discord/login")
def discord_login() -> RedirectResponse:
    if not get_settings().discord_client_id:
        raise HTTPException(404, "Discord sign-in is not configured")
    nonce = secrets.token_urlsafe(24)
    return _discord_redirect(nonce, nonce)


def _safe_next(path: str) -> str:
    """Only a path on this site, so the link flow can't be used to bounce people elsewhere."""
    if not path.startswith("/") or path.startswith("//") or "\\" in path or "|" in path:
        return "/"
    return path


@router.get("/discord/link")
def discord_link(user: CurrentUser, next: str = "/") -> RedirectResponse:
    """Attach a Discord account to the signed-in account (for example the password admin), so the
    bot's slash commands, buttons and DMs know who they are."""
    if not get_settings().discord_client_id:
        raise HTTPException(404, "Discord sign-in is not configured")
    nonce = secrets.token_urlsafe(24)
    return _discord_redirect(f"{nonce}|link|{user.id}|{_safe_next(next)}", nonce)


def _login_error(reason: str) -> RedirectResponse:
    """Back to the sign-in page with a message, instead of a bare JSON error in the browser."""
    resp = RedirectResponse(get_settings().public_url.rstrip("/") + "/login?" + urlencode({"error": reason}), 302)
    resp.delete_cookie(STATE_COOKIE)
    return resp


@router.get("/discord/callback")
def discord_callback(
    request: Request, db: DB, code: str = "", state: str = "", error: str = ""
) -> RedirectResponse:
    s = get_settings()
    if error:
        return _login_error("cancelled" if error == "access_denied" else "discord")
    signed = check_state(request.cookies.get(STATE_COOKIE, ""))
    expected, _, link = (signed or "").partition("|")
    if not code or not state or not expected or not secrets.compare_digest(expected, state):
        return _login_error("expired")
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
    except (httpx.HTTPError, KeyError, ValueError):
        return _login_error("discord")

    if link:
        return _link_discord(request, db, link, d)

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


def _owns_nothing(db: Session, user: User) -> bool:
    """An account made by signing in with Discord that never joined a campaign or made a character:
    safe to take its Discord id over when its owner links that Discord account to their real one."""
    from app.modules.campaigns.models import CampaignMember
    from app.modules.characters.models import Character

    if user.password_hash is not None or user.is_superuser:
        return False
    if db.scalar(select(CampaignMember.id).where(CampaignMember.user_id == user.id).limit(1)) is not None:
        return False
    return db.scalar(select(Character.id).where(Character.owner_id == user.id).limit(1)) is None


def _link_discord(request: Request, db: Session, link: str, d: dict) -> RedirectResponse:
    """The second half of /discord/link: the Discord account goes onto the signed-in account."""
    _, uid, nxt = (link.split("|", 2) + ["", ""])[:3]
    target = get_settings().public_url.rstrip("/") + _safe_next(nxt)
    sep = "&" if "?" in target else "?"

    def done(result: str) -> RedirectResponse:
        resp = RedirectResponse(f"{target}{sep}{urlencode({'discord': result})}", status_code=302)
        resp.delete_cookie(STATE_COOKIE)
        return resp

    user = user_from_request(request, db)
    if user is None or str(user.id) != uid:
        return done("expired")
    other = db.scalar(select(User).where(User.discord_id == d["id"]))
    replaced = None
    if other is not None and other.id != user.id:
        if not _owns_nothing(db, other):
            return done("taken")
        other.discord_id = None  # an empty account left by an earlier "Sign in with Discord"
        replaced = str(other.id)
        db.flush()
    user.discord_id = d["id"]
    if not user.avatar_url:
        user.avatar_url = _avatar(d)
    audit(db, "user.discord.link", actor_id=user.id, target_type="user", target_id=user.id, replaced=replaced)
    db.commit()
    return done("linked")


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


# Throttling, per client IP (needs Redis; SWAG adds a coarser limit in front):
IP_FAILURES = 20  # wrong passwords from one address, any account, per window
PAIR_FAILURES = 5  # wrong passwords for one account from one address, per window
WINDOW = timedelta(minutes=15)
# Account-wide lock, whatever the address. High, so that strangers can't easily lock the admin out,
# while a slow spread-out guessing attempt still gets stopped.
MAX_FAILURES = 50
LOCKOUT = timedelta(minutes=15)
# Each scrypt check uses about 32 MB; cap how many run at once so a burst can't exhaust memory.
_HASHING = threading.BoundedSemaphore(4)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _throttled(ip: str, username: str) -> bool:
    r = _redis()
    if r is None:
        return False
    try:
        return int(r.get(f"marches:loginfail:ip:{ip}") or 0) >= IP_FAILURES or int(
            r.get(f"marches:loginfail:pair:{ip}:{username.lower()}") or 0
        ) >= PAIR_FAILURES
    except Exception:  # noqa: BLE001  Redis down: fall back to the account lock only
        return False


def _record_failure(ip: str, username: str) -> None:
    r = _redis()
    if r is None:
        return
    try:
        for key in (f"marches:loginfail:ip:{ip}", f"marches:loginfail:pair:{ip}:{username.lower()}"):
            r.incr(key)
            r.expire(key, int(WINDOW.total_seconds()), nx=True)
    except Exception as exc:  # noqa: BLE001  Redis down: the account lock still applies
        logging.getLogger(__name__).warning("login throttle unavailable: %s", exc)


def _check(password: str, stored: str) -> bool:
    with _HASHING:
        return verify_password(password, stored)


class PasswordLoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1000)


@router.post("/login", response_model=UserOut)
def password_login(body: PasswordLoginIn, request: Request, response: Response, db: DB) -> User:
    """Sign-in for local accounts (e.g. a site admin who never uses Discord).
    Throttles by address (5 wrong tries per account, 20 overall, per 15 minutes) and locks the
    account itself after 50 wrong tries in a row."""
    bad = HTTPException(401, "Wrong username or password")
    too_many = HTTPException(429, "Too many wrong passwords. Try again in a few minutes.")
    ip = _client_ip(request)
    if _throttled(ip, body.username):
        raise too_many
    user = db.scalar(select(User).where(User.username == body.username, User.password_hash.is_not(None)))
    if user is None:
        _check(body.password, DUMMY_HASH)
        _record_failure(ip, body.username)
        raise bad
    now = utcnow()
    if user.locked_until and user.locked_until > now:
        raise too_many
    if not _check(body.password, user.password_hash or ""):
        _record_failure(ip, body.username)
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
    if not _check(body.current_password, user.password_hash):
        raise HTTPException(403, "Current password is wrong")
    if problem := check_strength(body.new_password):
        raise HTTPException(422, problem)
    user.password_hash = hash_password(body.new_password)
    user.session_version += 1  # signs out other sessions
    audit(db, "user.password.change", actor_id=user.id, target_type="user", target_id=user.id)
    db.commit()
    issue_session(response, user.id, user.session_version)
