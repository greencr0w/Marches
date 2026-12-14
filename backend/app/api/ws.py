"""WebSocket live updates: /ws/campaigns/{id}. Forwards id-only events from Redis pub/sub."""

import asyncio
import contextlib
import logging
import uuid
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from app.core.config import get_settings
from app.core.db import get_db
from app.core.deps import get_membership, user_from_request
from app.core.events import channel

log = logging.getLogger(__name__)
router = APIRouter()


def _origin_ok(ws: WebSocket) -> bool:
    origin = ws.headers.get("origin")
    if origin is None:
        return True  # non-browser clients (bot, CLI) carry no Origin
    allowed = urlparse(get_settings().public_url)
    o = urlparse(origin)
    return (o.scheme, o.netloc) == (allowed.scheme, allowed.netloc)


@router.websocket("/ws/campaigns/{campaign_id}")
async def campaign_events(ws: WebSocket, campaign_id: uuid.UUID) -> None:
    if not _origin_ok(ws):
        await ws.close(code=4403)
        return
    db = next(get_db())
    try:
        user = user_from_request(ws, db)  # type: ignore[arg-type]
        if user is None:
            await ws.close(code=4401)
            return
        try:
            get_membership(db, campaign_id, user)
        except HTTPException:
            await ws.close(code=4404)
            return
    finally:
        db.close()

    url = get_settings().redis_url
    if not url:
        await ws.close(code=4503)
        return

    import redis.asyncio as aioredis

    await ws.accept()
    client = aioredis.Redis.from_url(url)
    pubsub = client.pubsub()
    await pubsub.subscribe(channel(campaign_id))

    async def pump() -> None:
        async for msg in pubsub.listen():
            if msg.get("type") == "message":
                await ws.send_text(msg["data"].decode())

    task = asyncio.create_task(pump())
    try:
        while True:
            await ws.receive_text()  # we ignore client messages; this detects disconnects
    except WebSocketDisconnect:
        pass
    finally:
        task.cancel()
        with contextlib.suppress(Exception):
            await pubsub.unsubscribe()
            await pubsub.aclose()
            await client.aclose()
