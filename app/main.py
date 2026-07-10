"""
StockGenius v2 — FastAPI Application
AI-powered stock research platform (under active development).
"""
import logging
import os
from datetime import datetime, timezone
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

# ─── CORS ──────────────────────────────
# Read allowed origins from env; default to same-origin only
ALLOWED_ORIGINS = os.getenv("CORS_ORIGINS", "").split(",")
ALLOWED_ORIGINS = [o.strip() for o in ALLOWED_ORIGINS if o.strip()]
if not ALLOWED_ORIGINS:
    # Default: only allow the server's own host
    ALLOWED_ORIGINS = ["http://localhost:8798", "http://127.0.0.1:8798"]

app = FastAPI(
    title="StockGenius API",
    version="2.0.0",
    description="AI-powered stock research platform — deterministic scoring + multi-agent analysis",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET"],           # Read-only by default
    allow_headers=["Content-Type", "Authorization"],
    allow_credentials=False,
)


# ─── Startup / Shutdown ────────────────
@app.on_event("startup")
async def startup():
    logger.info("StockGenius v2.0 starting on :8798")
    from app.database import init_db, init_redis
    await init_db()
    await init_redis()


@app.on_event("shutdown")
async def shutdown():
    from app.database import close_db, close_redis
    await close_db()
    await close_redis()


# ─── Register routers ──────────────────
from app.routers import market, analysis, portfolio, backtest, alerts, reports

API_PREFIX = "/api/v1"

app.include_router(market.router, prefix=API_PREFIX, tags=["Market"])
app.include_router(analysis.router, prefix=API_PREFIX, tags=["Analysis"])
app.include_router(portfolio.router, prefix=API_PREFIX, tags=["Portfolio"])
app.include_router(backtest.router, prefix=API_PREFIX, tags=["Backtest"])
app.include_router(alerts.router, prefix=API_PREFIX, tags=["Alerts"])
app.include_router(reports.router, prefix=API_PREFIX, tags=["Reports"])


# ─── Routes ────────────────────────────
@app.get("/")
async def root():
    return {
        "service": "StockGenius",
        "version": "2.0.0",
        "docs": "/docs",
        "health": "/api/v1/health",
    }


@app.get("/api/v1/health")
async def health():
    """Health check — verifies database, Redis, and LLM connectivity."""
    services = {}
    all_ok = True

    # Check PostgreSQL
    try:
        from app.database import get_db
        async with get_db() as conn:
            await conn.fetchval("SELECT 1")
        services["postgres"] = "up"
    except Exception:
        services["postgres"] = "down"
        all_ok = False

    # Check Redis
    try:
        from app.database import _redis
        if _redis:
            await _redis.ping()
            services["redis"] = "up"
        else:
            services["redis"] = "not_configured"
            all_ok = False
    except Exception:
        services["redis"] = "down"
        all_ok = False

    # Check LLM
    try:
        from app.config import settings
        if settings.KOPI_API_KEY or settings.OPENAI_API_KEY or settings.ANTHROPIC_API_KEY:
            services["llm"] = "configured"
        else:
            services["llm"] = "not_configured"
    except Exception:
        services["llm"] = "unknown"

    return {
        "status": "ok" if all_ok else "degraded",
        "version": "2.0.0",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "services": services,
    }
