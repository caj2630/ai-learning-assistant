"""FastAPI application entrypoint."""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text

from .config import get_settings
from .csrf import OriginCheckMiddleware
from .db import create_all, engine
from .jobs.daily_practice import run_daily_practice
from .jobs.nightly import run_nightly, seconds_until_next_run
from .jobs.reminders import run_reminders
from .limiter import limiter
from .routers import auth, chat, daily, dashboard, exams, knowledge, logs, recommendations, weather
from .routers import settings as settings_router
from .services.knowledge import ensure_schema

settings = get_settings()
logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))

if settings.sentry_dsn:
    import sentry_sdk

    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.app_env,
        traces_sample_rate=0.1,
    )


async def _nightly_loop() -> None:
    logger = logging.getLogger("app.nightly")
    while True:
        await asyncio.sleep(seconds_until_next_run(settings.nightly_at_utc))
        try:
            await asyncio.to_thread(run_nightly)
        except Exception:
            logger.exception("nightly recommendation job failed")


async def _reminder_loop() -> None:
    """Poll every few minutes; run_reminders is idempotent per user per day."""
    logger = logging.getLogger("app.reminders")
    while True:
        await asyncio.sleep(settings.reminder_poll_seconds)
        try:
            await asyncio.to_thread(run_reminders)
        except Exception:
            logger.exception("reminder job failed")


async def _daily_practice_loop() -> None:
    logger = logging.getLogger("app.daily_practice")
    while True:
        await asyncio.sleep(seconds_until_next_run(settings.daily_practice_at_utc))
        try:
            await asyncio.to_thread(run_daily_practice)
        except Exception:
            logger.exception("daily practice job failed")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    create_all()
    ensure_schema(engine)
    tasks: list[asyncio.Task] = []
    if settings.enable_scheduler:
        tasks.append(asyncio.create_task(_nightly_loop()))
        tasks.append(asyncio.create_task(_reminder_loop()))
        tasks.append(asyncio.create_task(_daily_practice_loop()))
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(title="AI Learning Assistant", version="0.1.0", lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=settings.cors_origin_regex_or_none,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Added after CORS so it sits inside the security-header wrapper (403 responses
# still get the headers) but before the router. Only unsafe methods are checked,
# so CORS preflight (OPTIONS) passes through untouched.
#
# Note: a blocked origin deliberately gets no `Access-Control-Allow-Origin`, so
# the browser reports a CORS failure rather than the 403 detail. That is correct
# — it must not be able to read a response from an origin we do not trust.
app.add_middleware(OriginCheckMiddleware)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


@app.get("/health")
def health() -> JSONResponse:
    """Liveness/readiness probe: the service is healthy only when the DB answers."""
    db_ok = _db_ok()
    return JSONResponse(
        status_code=200 if db_ok else 503,
        content={
            "status": "ok" if db_ok else "degraded",
            "db": "ok" if db_ok else "error",
        },
    )


def _db_ok() -> bool:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:  # pragma: no cover - exercised via monkeypatch in tests
        logging.getLogger("app.health").exception("database health check failed")
        return False


app.include_router(auth.router, prefix="/api")
app.include_router(exams.router, prefix="/api")
app.include_router(logs.router, prefix="/api")
app.include_router(recommendations.router, prefix="/api")
app.include_router(dashboard.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(knowledge.router, prefix="/api")
app.include_router(daily.router, prefix="/api")
app.include_router(settings_router.router, prefix="/api")
app.include_router(weather.router, prefix="/api")


def _mount_frontend() -> None:
    """Optionally serve the built SPA from the same origin (demo/self-host)."""
    if not settings.serve_frontend_dir:
        return
    root = Path(settings.serve_frontend_dir).resolve()
    index = root / "index.html"
    if not index.is_file():
        logging.getLogger("app.main").warning(
            "SERVE_FRONTEND_DIR=%s has no index.html; SPA serving disabled",
            root,
        )
        return

    assets = root / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str) -> FileResponse:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (root / full_path).resolve()
        if candidate.is_file() and root in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index)


_mount_frontend()
