"""Request ids, access logs and one error shape for every failure.

Every response carries an X-Request-ID header (the caller's, if it sent a sane one), and every log
line written while handling that request carries the same id, so a user's "it said error abc123"
leads straight to the traceback. Errors always come back as JSON: {"detail": ..., "request_id": ...}.
"""

import json
import logging
import re
import time
import uuid
from contextvars import ContextVar

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.types import ASGIApp, Message, Receive, Scope, Send

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
_VALID_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
access_log = logging.getLogger("marches.access")
log = logging.getLogger("marches.error")


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line, for log shippers (LOG_FORMAT=json)."""

    _SKIP = set(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {"message", "request_id"}

    def format(self, record: logging.LogRecord) -> str:
        out = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        out.update({k: v for k, v in record.__dict__.items() if k not in self._SKIP})
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, default=str)


def setup_logging(fmt: str = "text", level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.addFilter(_RequestIdFilter())
    if fmt == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    # Our access line carries the request id and timing; uvicorn's own would just repeat it.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


class RequestContextMiddleware:
    """Pure ASGI (so it also wraps WebSockets and sees every exception): sets the request id,
    writes one access-log line per HTTP request, and turns an unhandled exception into a JSON 500."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        incoming = dict(scope.get("headers") or []).get(b"x-request-id", b"").decode("latin-1")
        rid = incoming if _VALID_ID.match(incoming) else uuid.uuid4().hex[:16]
        token = request_id_var.set(rid)
        start = time.perf_counter()
        status = 500
        started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status, started
            if message["type"] == "http.response.start":
                started = True
                status = message["status"]
                message.setdefault("headers", [])
                message["headers"] = [*message["headers"], (b"x-request-id", rid.encode())]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            log.exception("unhandled error on %s %s", scope.get("method", "WS"), scope.get("path"))
            if scope["type"] == "http" and not started:
                resp = JSONResponse(
                    {"detail": "Something went wrong on our side. Please try again.", "request_id": rid},
                    status_code=500,
                )
                await resp(scope, receive, send_wrapper)
            elif scope["type"] == "http":
                raise
        finally:
            if scope["type"] == "http" and scope.get("path") != "/api/health":
                access_log.info(
                    "%s %s %s %.0fms", scope.get("method"), scope.get("path"), status,
                    (time.perf_counter() - start) * 1000,
                    extra={"method": scope.get("method"), "path": scope.get("path"), "status": status,
                           "duration_ms": round((time.perf_counter() - start) * 1000, 1)},
                )
            request_id_var.reset(token)


def install(app: FastAPI) -> None:
    @app.exception_handler(IntegrityError)
    async def _conflict(request: Request, exc: IntegrityError) -> JSONResponse:
        # A unique or foreign-key rule refused the write, nearly always because two requests raced
        # (a double click, two tabs). The session is rolled back when the request's DB session closes.
        log.warning("integrity conflict on %s %s: %s", request.method, request.url.path, exc.orig)
        return JSONResponse(
            {"detail": "That clashed with another change made at the same moment. Reload and try again.",
             "request_id": request_id_var.get()},
            status_code=409,
        )

    @app.exception_handler(OperationalError)
    async def _db_down(request: Request, exc: OperationalError) -> JSONResponse:
        if isinstance(exc.orig, psycopg.errors.TransactionRollbackError):  # deadlock / serialization
            log.warning("transaction conflict on %s %s: %s", request.method, request.url.path, exc.orig)
            return JSONResponse(
                {"detail": "That clashed with another change made at the same moment. Please try again.",
                 "request_id": request_id_var.get()},
                status_code=409,
            )
        log.error("database unavailable on %s %s: %s", request.method, request.url.path, exc.orig)
        return JSONResponse(
            {"detail": "The database is unavailable right now. Please try again shortly.",
             "request_id": request_id_var.get()},
            status_code=503, headers={"Retry-After": "5"},
        )

    @app.exception_handler(PoolTimeout)
    async def _busy(request: Request, exc: PoolTimeout) -> JSONResponse:
        log.error("database pool exhausted on %s %s", request.method, request.url.path)
        return JSONResponse(
            {"detail": "Marches is very busy right now. Please try again in a moment.",
             "request_id": request_id_var.get()},
            status_code=503, headers={"Retry-After": "5"},
        )

    app.add_middleware(RequestContextMiddleware)
