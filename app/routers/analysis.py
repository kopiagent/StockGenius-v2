"""
Analysis router — full stock analysis pipeline with scoring + agents.
"""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, HTTPException

from app.agents import run_analysis_pipeline
from app.config import settings
from app.database import cache_get, cache_set
from app.models.schemas import AnalysisReport

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/ai-analysis/{symbol}")
async def get_ai_analysis(symbol: str):
    """Full AI analysis — scoring + multi-agent pipeline."""
    sym = symbol.upper()
    cache_key = f"analysis:{sym}"

    try:
        cached = await cache_get(cache_key)
        if cached:
            return json.loads(cached) if isinstance(cached, str) else cached
    except Exception:
        pass

    try:
        ctx, report = await run_analysis_pipeline(sym)
        # Add top-level disclaimer to every analysis response
        if isinstance(report, dict):
            report["disclaimer"] = (
                "This analysis is for informational and educational purposes only and does not constitute "
                "investment advice, a recommendation, or an offer to buy or sell any securities. "
                "StockGenius is not a registered investment advisor, broker-dealer, or financial planner. "
                "AI-generated scores may contain errors. Past performance does not guarantee future results. "
                "All investments carry risk including loss of principal. Consult a licensed financial advisor. "
                "By using StockGenius, you acknowledge investment decisions are at your own risk."
            )
            report["company"] = "StockGenius · Kopi Ai Agent Pte Ltd (Singapore)"
        # report is a plain dict from our pipeline — return as-is
        try:
            await cache_set(cache_key, report, settings.CACHE_TTL_ANALYSIS)
        except Exception:
            pass
        return report
    except Exception as e:
        logger.error("Analysis failed for %s: %s", sym, e, exc_info=True)
        raise HTTPException(500, f"Analysis failed: {str(e)}")


@router.get("/scoring/{symbol}")
async def get_scoring(symbol: str) -> dict:
    """
    Get just the deterministic scoring breakdown (no LLM, fast).
    Computes the 8-dimension composite score only.
    """
    sym = symbol.upper()

    from app.scoring.engine import engine as scoring_engine
    from app.services.data_service import data_service

    # Gather minimal data for scoring
    chart = await data_service.get_chart(sym, period="3mo")
    closes = [c["c"] for c in chart.get("candles", []) if c.get("c")]
    fund = await data_service.get_fundamentals(sym)

    # Extract numeric values
    def _safe(v):
        if isinstance(v, (int, float)):
            return float(v)
        try:
            return float(str(v).replace("$", "").replace(",", ""))
        except (ValueError, TypeError):
            return -1.0

    def _parse_pct(v):
        if isinstance(v, (int, float)):
            return float(v)
        if isinstance(v, str):
            try:
                return float(v.replace("%", ""))
            except ValueError:
                return -1.0
        return -1.0

    composite = scoring_engine.compute({
        "closes": closes,
        "fundamentals": {
            "pe": _safe(fund.get("pe")),
            "eps": _safe(fund.get("eps")),
            "profit_margin": _parse_pct(fund.get("profitMargin")),
        },
        "news_sentiment": 0.0,
    })

    return composite.model_dump()


@router.get("/llm-status")
async def llm_status() -> dict:
    """Check LLM provider health status."""
    from app.llm.router import router as llm_router
    return llm_router.get_status()
