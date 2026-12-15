"""Session cookies and CSRF.

The session cookie is HttpOnly and signed with SECRET_KEY. Unsafe requests must also send
X-CSRF-Token equal to the readable marches_csrf cookie (double-submit), which a cross-site
page cannot read or forge.
"""

import secrets
import uuid

from fastapi import Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.core.config import get_settings

SESSION_COOKIE = "marches_session"
CSRF_COOKIE = "marches_csrf"
CSRF_HEADER = "x-csrf-token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _serializer(salt: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key, salt=salt)


def issue_session(response: Response, user_id: uuid.UUID, session_version: int) -> None:
    s = get_settings()
    token = _serializer("session").dumps({"uid": str(user_id), "sv": session_version})
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=s.session_max_age_days * 86400,
        httponly=True,
        secure=s.secure_cookies,
        samesite="lax",
        path="/",
    )


def clear_session(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")


def read_session(request: Request) -> tuple[uuid.UUID, int] | None:
    raw = request.cookies.get(SESSION_COOKIE)
    if not raw:
        return None
    try:
        data = _serializer("session").loads(raw, max_age=get_settings().session_max_age_days * 86400)
        return uuid.UUID(data["uid"]), int(data["sv"])
    except (BadSignature, SignatureExpired, KeyError, ValueError):
        return None


def ensure_csrf_cookie(request: Request, response: Response) -> str:
    token = request.cookies.get(CSRF_COOKIE)
    if not token:
        token = secrets.token_urlsafe(32)
        response.set_cookie(
            CSRF_COOKIE, token, httponly=False, secure=get_settings().secure_cookies, samesite="strict", path="/"
        )
    return token


BOT_HEADER = "x-discord-user"


def bot_token_ok(request: Request) -> bool:
    """True when the request carries the Discord bot's shared secret."""
    expected = get_settings().bot_api_token
    if len(expected) < 32:
        return False
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bot "):
        return False
    return secrets.compare_digest(auth[4:].encode(), expected.encode())


API_KEY_PREFIX = "mk_"


def bearer_key(request: Request) -> str | None:
    """The API key from "Authorization: Bearer mk_...", if the request carries one."""
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer ") and auth[7:].strip().startswith(API_KEY_PREFIX):
        return auth[7:].strip()
    return None


def csrf_ok(request: Request) -> bool:
    if request.method in SAFE_METHODS:
        return True
    if bearer_key(request):
        return True  # an API key never rides on cookies, so a cross-site page can't use it
    if bot_token_ok(request):
        return True  # no cookies involved, so there is nothing for a cross-site page to ride on
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get(CSRF_HEADER)
    return bool(cookie) and bool(header) and secrets.compare_digest(cookie, header)


def sign_state(value: str) -> str:
    return _serializer("oauth-state").dumps(value)


def check_state(signed: str, max_age: int = 600) -> str | None:
    try:
        return _serializer("oauth-state").loads(signed, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
