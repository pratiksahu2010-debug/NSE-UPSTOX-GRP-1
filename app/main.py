import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, time

from fastapi import FastAPI, Response

import app.database as database
from app.config import settings
from app.session import IST

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
# httpx logs full request URLs at INFO, and the Telegram URL contains the bot token.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

VERSION = "2.0.0"
REFRESH_AT = time(8, 45)   # daily: new instrument master, futures roll, fresh history
runtime = None
startup_error: str | None = None


def _build_runtime():
    from app.runtime import MarketRuntime
    return MarketRuntime()


async def _supervise_runtime() -> None:
    """Start the runtime, retry failed starts, and rebuild it each trading morning."""
    global runtime, startup_error
    delay = 30.0
    while True:
        try:
            runtime = await asyncio.to_thread(_build_runtime)
            if database.pool is None:
                await database.init_db()
            await runtime.start()
            runtime.initializing = False
            startup_error, delay = None, 30.0
            built = datetime.now(IST)
            while True:
                await asyncio.sleep(60)
                if getattr(runtime, "failed", lambda: False)():
                    logger.error("A worker task stopped; rebuilding the runtime")
                    break
                now = datetime.now(IST)
                if now.weekday() < 5 and now.time() >= REFRESH_AT and built < datetime.combine(
                        now.date(), REFRESH_AT, tzinfo=IST):
                    logger.info("Daily refresh")
                    break
            await runtime.stop()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            startup_error = type(exc).__name__
            logger.exception("Runtime start failed; retrying in %.0fs", delay)
            if runtime is not None:
                runtime.initializing = False
                runtime.startup_error = startup_error
                await runtime.stop()
            await asyncio.sleep(delay)
            delay = min(delay * 2, 600.0)


@asynccontextmanager
async def lifespan(app):
    global runtime, startup_error
    settings.validate_runtime()
    runtime = startup_error = None
    task = asyncio.create_task(_supervise_runtime(), name="runtime-supervisor")
    try:
        yield  # bind the port first; everything else happens in the background
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        if runtime is not None:
            await runtime.stop()
        await database.close_db()


app = FastAPI(title="NSE Group 1 Hunter", version=VERSION, lifespan=lifespan)


@app.api_route("/ping", methods=["GET", "HEAD"], include_in_schema=False)
async def ping():
    """Cheap liveness probe; deliberately independent of DB and market runtime."""
    return Response(status_code=200)


@app.get("/health")
async def health():
    ready = bool(database.pool is not None and runtime is not None and runtime.healthy())
    return {
        "service": "ready" if ready else "not_ready",
        "version": VERSION,
        "database_connected": database.pool is not None,
        "startup_error": startup_error,
        "engines": {"momentum_explosion": settings.enable_momentum,
                    "vwap_trend_pullback": settings.enable_vwap_pullback},
        "signal_only": True,
        "orders_enabled": False,
        "market": runtime.health() if runtime is not None else None,
        "telegram_alerts_enabled": bool(settings.telegram_bot_token and settings.telegram_chat_id),
    }


@app.get("/")
async def root():
    return {"service": "NSE Group 1 Hunter", "version": VERSION}


@app.head("/")
async def root_head():
    return Response(status_code=200)
