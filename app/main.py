"""
StockGenius v2 — FastAPI Application
Production-grade AI stock research platform.
"""
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")

app = FastAPI(
    title="StockGenius API",
    version="2.0.0",
    description="Production-grade AI stock research platform — deterministic scoring + multi-agent analysis",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── Register routers with /api/v1 prefix ──────────
from app.routers import market, analysis, portfolio, backtest, alerts, reports

API_PREFIX = "/api/v1"

app.include_router(market.router, prefix=API_PREFIX, tags=["Market"])
app.include_router(analysis.router, prefix=API_PREFIX, tags=["Analysis"])
app.include_router(portfolio.router, prefix=API_PREFIX, tags=["Portfolio"])
app.include_router(backtest.router, prefix=API_PREFIX, tags=["Backtest"])
app.include_router(alerts.router, prefix=API_PREFIX, tags=["Alerts"])
app.include_router(reports.router, prefix=API_PREFIX, tags=["Reports"])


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
    from datetime import datetime, timezone
    return {
        "status": "ok",
        "version": "2.0.0",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.on_event("startup")
async def startup():
    logging.info("StockGenius v2.0 starting on :8798")
