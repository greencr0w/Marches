"""Rate limits and a short cache for sheet imports, kept in Redis. Without Redis (tests, a bare dev
setup) the limits are skipped and nothing is cached."""

import json
import logging
import time
import uuid
from typing import Any

from app.core.config import get_settings
from app.core.events import _client as _redis
from app.integrations.sheets.base import SheetImportError

log = logging.getLogger(__name__)
CACHE_SECONDS = 600
SPACING_MS = 2000  # at most one outside fetch every 2 seconds for the whole server
SPACING_WAIT_S = 6.0


def check_user(user_id: uuid.UUID) -> None:
    r = _redis()
    if r is None:
        return
    key = f"marches:sheetimport:user:{user_id}"
    try:
        n = r.incr(key)
        r.expire(key, 3600, nx=True)
    except Exception as exc:  # noqa: BLE001
        log.warning("sheet import limit unavailable: %s", exc)
        return
    if n > get_settings().sheet_imports_per_hour:
        raise SheetImportError("rate_limited", "That's a lot of imports in the last hour. Try again later.", status=429)


def cached(provider: str, external_id: str) -> dict[str, Any] | None:
    r = _redis()
    if r is None:
        return None
    try:
        v = r.get(f"marches:sheetcache:{provider}:{external_id}")
        return json.loads(v) if v else None
    except Exception:  # noqa: BLE001
        return None


def store(provider: str, external_id: str, raw: dict[str, Any]) -> None:
    r = _redis()
    if r is None:
        return
    try:
        r.set(f"marches:sheetcache:{provider}:{external_id}", json.dumps(raw), ex=CACHE_SECONDS)
    except Exception as exc:  # noqa: BLE001
        log.warning("sheet cache unavailable: %s", exc)


def before_fetch(provider: str) -> None:
    """Space out requests to the provider and stop at the daily cap, so the server never looks like
    a scraper. Raises SheetImportError if the cap is reached or the queue is too long."""
    r = _redis()
    if r is None:
        return
    try:
        day = time.strftime("%Y%m%d", time.gmtime())
        n = r.incr(f"marches:sheetfetch:{provider}:{day}")
        r.expire(f"marches:sheetfetch:{provider}:{day}", 2 * 86400, nx=True)
        if n > get_settings().ddb_fetches_per_day:
            raise SheetImportError(
                "rate_limited", "This server has reached today's limit for D&D Beyond imports. "
                "Try tomorrow, or paste the sheet's JSON instead.", status=429,
            )
        deadline = time.monotonic() + SPACING_WAIT_S
        while not r.set(f"marches:sheetfetch:{provider}:slot", "1", nx=True, px=SPACING_MS):
            if time.monotonic() > deadline:
                raise SheetImportError("rate_limited", "Imports are busy. Try again in a moment.", status=429)
            time.sleep(0.25)
    except SheetImportError:
        raise
    except Exception as exc:  # noqa: BLE001
        log.warning("sheet fetch limit unavailable: %s", exc)
