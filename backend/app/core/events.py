"""Live-update fan-out through Redis pub/sub.

Events carry only ids and a type, never content: each client refetches through the API,
which applies its own permission checks. That way a DM-only change can't leak over the socket.
"""

import json
import logging
import uuid
from functools import lru_cache

from app.core.config import get_settings

log = logging.getLogger(__name__)


def channel(campaign_id: uuid.UUID | str) -> str:
    return f"marches:campaign:{campaign_id}"


def user_channel(user_id: uuid.UUID | str) -> str:
    """Events for one person only (their notifications, their membership changing)."""
    return f"marches:user:{user_id}"


@lru_cache
def _client():
    url = get_settings().redis_url
    if not url:
        return None
    import redis

    return redis.Redis.from_url(url, socket_connect_timeout=1, socket_timeout=1)


def publish(campaign_id: uuid.UUID, event_type: str, **ids: object) -> None:
    _send(channel(campaign_id), event_type, ids)


def publish_user(user_id: uuid.UUID, event_type: str, **ids: object) -> None:
    _send(user_channel(user_id), event_type, ids)


def _send(chan: str, event_type: str, ids: dict) -> None:
    client = _client()
    if client is None:
        return
    payload = {"type": event_type, **{k: str(v) for k, v in ids.items()}}
    try:
        client.publish(chan, json.dumps(payload))
    except Exception as exc:  # noqa: BLE001  live updates are best-effort
        log.warning("event publish failed: %s", exc)
