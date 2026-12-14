"""Heartbeats for the background services, so /api/health and Docker can tell when one has stopped.

Each scheduled task records when it last finished. The scheduler runs publish_due every minute,
so a stale "publish_due" beat means the scheduler or the worker is down.
"""

import logging
import time

from app.core.events import _client

log = logging.getLogger(__name__)

KEY = "marches:heartbeat:"
# How old a beat may get before the component counts as down (seconds).
LIMITS = {"publish_due": 300, "reminders": 300, "currency_resets": 3600, "discord_bot": 300}


def beat(name: str) -> None:
    client = _client()
    if client is None:
        return
    try:
        client.set(KEY + name, str(time.time()), ex=7 * 86400)
    except Exception as exc:  # noqa: BLE001  best-effort, like live updates
        log.warning("heartbeat %s failed: %s", name, exc)


def ages() -> dict[str, float | None]:
    """Seconds since each component's last beat; None when it has never beaten (or Redis is off)."""
    client = _client()
    out: dict[str, float | None] = {k: None for k in LIMITS}
    if client is None:
        return out
    now = time.time()
    for name in LIMITS:
        raw = client.get(KEY + name)
        out[name] = round(now - float(raw), 1) if raw else None
    return out


def stale(name: str) -> bool:
    age = ages().get(name)
    return age is None or age > LIMITS[name]
