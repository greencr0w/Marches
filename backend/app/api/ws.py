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
from app.core.events import channel, user_channel
from app.core.security import bot_token_ok
from app.modules.users.models import User

log = logging.getLogger(__name__)
router = APIRouter()


def _origin_ok(ws: WebSocket) -> bool:
    origin = ws.headers.get("origin")
    if origin is None:
        return True  # non-browser clients (bot, CLI) carry no Origin
    allowed = urlparse(get_settings().public_url)
    o = urlparse(origin)
    return (o.scheme, o.netloc) == (allowed.scheme, allowed.netloc)


def _still_member(campaign_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    db = next(get_db())
    try:
        user = db.get(User, user_id)
        if user is None:
            return False
        get_membership(db, campaign_id, user)
        return True
    except HTTPException:
        return False
    finally:
        db.close()


def _authorise(ws: WebSocket, campaign_id: uuid.UUID) -> tuple[int, uuid.UUID | None]:
    """(close code, user id): code 0 means the caller may watch this campaign."""
    db = next(get_db())
    try:
        user = user_from_request(ws, db)  # type: ignore[arg-type]
        if user is None:
            return 4401, None
        try:
            get_membership(db, campaign_id, user)
        except HTTPException:
            return 4404, None
        return 0, user.id
    finally:
        db.close()


@router.websocket("/ws/campaigns/{campaign_id}")
async def campaign_events(ws: WebSocket, campaign_id: uuid.UUID) -> None:
    if not _origin_ok(ws):
        await ws.close(code=4403)
        return
    if bot_token_ok(ws):  # type: ignore[arg-type]
        await ws.close(code=4401)  # the bot polls the outbox; it never needs live updates
        return
    # The database lookups are blocking: run them off the event loop so one slow query
    # can't stall every other open socket.
    code, user_id = await asyncio.to_thread(_authorise, ws, campaign_id)
    if code:
        await ws.close(code=code)
        return

    url = get_settings().redis_url
    if not url:
        await ws.close(code=4503)
        return

    import redis.asyncio as aioredis

    await ws.accept()
    client = aioredis.Redis.from_url(url)
    pubsub = client.pubsub()
    await pubsub.subscribe(channel(campaign_id), user_channel(user_id))

    async def pump() -> None:
        async for msg in pubsub.listen():
            if msg.get("type") != "message":
                continue
            data = msg["data"].decode()
            # Removed from the campaign (or the role changed): stop streaming if they no longer belong.
            if '"membership.changed"' in data and not await asyncio.to_thread(_still_member, campaign_id, user_id):
                await ws.close(code=4404)
                return
            await ws.send_text(data)

    task = asyncio.create_task(pump())
    try:
        while not task.done():
            receive = asyncio.create_task(ws.receive_text())
            await asyncio.wait({receive, task}, return_when=asyncio.FIRST_COMPLETED)
            if not receive.done():
                receive.cancel()
                break
            receive.result()  # we ignore client messages; this raises on disconnect
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        task.cancel()
        with contextlib.suppress(Exception):
            await pubsub.unsubscribe()
            await pubsub.aclose()
            await client.aclose()
