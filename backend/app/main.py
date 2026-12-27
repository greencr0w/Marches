import logging

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import ws
from app.core import heartbeat
from app.core.config import get_settings
from app.core.db import get_engine
from app.core.events import _client as _redis_client
from app.core.observability import install as install_observability
from app.core.observability import setup_logging
from app.core.security import csrf_ok
from app.modules.adventures.attributes import router as adventure_fields_router
from app.modules.adventures.router import router as adventures_router
from app.modules.apikeys.router import router as apikeys_router
from app.modules.campaigns.router import router as campaigns_router
from app.modules.catchup.router import router as catchup_router
from app.modules.characters.rolls import router as rolls_router
from app.modules.characters.router import router as characters_router
from app.modules.characters.sheets import router as sheets_router
from app.modules.discord.router import bot as bot_router
from app.modules.discord.router import router as discord_router
from app.modules.downtime.router import router as downtime_router
from app.modules.economy.router import router as economy_router
from app.modules.economy.sheet_gear import router as sheet_gear_router
from app.modules.economy.shops import router as shops_router
from app.modules.economy.trades import router as trades_router
from app.modules.export.router import router as export_router
from app.modules.factions.router import router as factions_router
from app.modules.handouts.router import router as handouts_router
from app.modules.hubs.outcomes import router as outcomes_router
from app.modules.hubs.router import router as hubs_router
from app.modules.imports.router import router as import_router
from app.modules.journals.router import router as journal_router
from app.modules.ledger.router import router as ledger_router
from app.modules.maps.router import router as maps_router
from app.modules.maps.sketches import router as sketches_router
from app.modules.media.router import router as media_router
from app.modules.notifications.router import router as notifications_router
from app.modules.proposals.router import router as proposals_router
from app.modules.safety.router import router as safety_router
from app.modules.scheduling.router import router as scheduling_router
from app.modules.stats.router import router as stats_router
from app.modules.tables.router import router as tables_router
from app.modules.users.router import router as auth_router
from app.modules.wiki.router import router as wiki_router
from app.modules.wiki.templates import router as wiki_templates_router
from app.modules.worldcal.router import router as worldcal_router
from app.rulesets import available_rulesets

setup_logging(get_settings().log_format, get_settings().log_level)

_docs = get_settings().api_docs or get_settings().dev_login
app = FastAPI(
    title="Marches API", version="0.1.0", docs_url="/api/docs" if _docs else None, redoc_url=None,
    openapi_url="/api/openapi.json" if _docs else None,
)


@app.middleware("http")
async def csrf_middleware(request: Request, call_next):
    if request.url.path.startswith("/api/") and not csrf_ok(request):
        return JSONResponse({"detail": "Missing or invalid CSRF token"}, status_code=403)
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    return response


# Added last so it wraps everything above: request ids, access log, JSON errors.
install_observability(app)

api = APIRouter(prefix="/api")


@api.get("/health", tags=["meta"])
def health() -> JSONResponse:
    """200 while the API can serve requests (the database answers). "checks" reports the rest:
    Redis (live updates, jobs) and how long ago each background service last ran."""
    try:
        with get_engine().connect() as conn:
            version = conn.execute(text("select version_num from alembic_version")).scalar()
    except Exception:  # report it as a health result, not a crash
        logging.getLogger(__name__).exception("health: database check failed")
        return JSONResponse({"status": "down", "version": app.version, "checks": {"database": "down"}}, status_code=503)
    checks: dict = {"database": "ok", "schema": version}
    redis_client = _redis_client()
    if redis_client is None:
        checks["redis"] = "off"
    else:
        try:
            redis_client.ping()
            checks["redis"] = "ok"
        except Exception:  # noqa: BLE001
            checks["redis"] = "down"
    ages = heartbeat.ages()
    checks["background"] = {
        name: {"seconds_ago": age, "ok": age is not None and age <= heartbeat.LIMITS[name]} for name, age in ages.items()
    }
    degraded = checks["redis"] == "down" or (
        checks["redis"] == "ok" and not all(v["ok"] for k, v in checks["background"].items() if k != "discord_bot")
    )
    return JSONResponse({"status": "degraded" if degraded else "ok", "version": app.version, "checks": checks})


@api.get("/rulesets", tags=["meta"])
def rulesets() -> list[dict]:
    return [r.describe() for r in available_rulesets()]


for r in (
    auth_router, campaigns_router, characters_router, rolls_router, sheets_router, adventures_router, adventure_fields_router,
    maps_router, sketches_router,
    journal_router, media_router, notifications_router, ledger_router, economy_router, sheet_gear_router, shops_router,
    trades_router,
    discord_router, bot_router, hubs_router, proposals_router, apikeys_router, outcomes_router, wiki_router, catchup_router, export_router,
    import_router, stats_router, scheduling_router, safety_router, worldcal_router, factions_router, downtime_router, tables_router, handouts_router, wiki_templates_router,
):
    api.include_router(r)

app.include_router(api)
app.include_router(ws.router)

if get_settings().dev_login:
    logging.getLogger(__name__).warning("DEV_LOGIN is enabled: anyone can sign in as anyone. Never use in production.")
