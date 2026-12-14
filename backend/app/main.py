import logging

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import ws
from app.core.config import get_settings
from app.core.db import get_engine
from app.core.security import csrf_ok
from app.modules.adventures.router import router as adventures_router
from app.modules.campaigns.router import router as campaigns_router
from app.modules.characters.router import router as characters_router
from app.modules.discord.router import bot as bot_router
from app.modules.discord.router import router as discord_router
from app.modules.journals.router import router as journal_router
from app.modules.ledger.router import router as ledger_router
from app.modules.maps.router import router as maps_router
from app.modules.media.router import router as media_router
from app.modules.notifications.router import router as notifications_router
from app.modules.users.router import router as auth_router
from app.rulesets import available_rulesets

logging.basicConfig(level=logging.INFO)

app = FastAPI(title="Marches API", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json")


@app.middleware("http")
async def csrf_middleware(request: Request, call_next):
    if request.url.path.startswith("/api/") and not csrf_ok(request):
        return JSONResponse({"detail": "Missing or invalid CSRF token"}, status_code=403)
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    return response


api = APIRouter(prefix="/api")


@api.get("/health", tags=["meta"])
def health() -> dict:
    with get_engine().connect() as conn:
        conn.execute(text("select 1"))
    return {"status": "ok", "version": app.version}


@api.get("/rulesets", tags=["meta"])
def rulesets() -> list[dict]:
    return [r.describe() for r in available_rulesets()]


for r in (
    auth_router, campaigns_router, characters_router, adventures_router, maps_router, journal_router,
    media_router, notifications_router, ledger_router, discord_router, bot_router,
):
    api.include_router(r)

app.include_router(api)
app.include_router(ws.router)

if get_settings().dev_login:
    logging.getLogger(__name__).warning("DEV_LOGIN is enabled: anyone can sign in as anyone. Never use in production.")
