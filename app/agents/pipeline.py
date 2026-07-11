"""
StockGenius — Multi-Agent System
Pipeline: Data → Bull → Bear → Risk → Compliance → Judge
Each agent receives scoring output + market data and produces structured arguments.
LLM explains scores but NEVER changes them.
"""
import json
import logging
from typing import Optional, Any
from ..llm.router import llm_json, llm_complete


def _score_to_dict(scores) -> dict:
    """Convert CompositeScore (Pydantic or dataclass) to dict."""
    if hasattr(scores, 'model_dump'):
        return scores.model_dump()
    if hasattr(scores, 'to_dict'):
        return _score_to_dict(scores)
    if isinstance(scores, dict):
        return scores
    return {}

def _score_attr(scores, attr, default=None):
    """Get attribute from Pydantic model or dict."""
    if isinstance(scores, dict):
        return scores.get(attr, default)
    return getattr(scores, attr, default)

logger = logging.getLogger(__name__)


async def run_data_agent(symbol: str, candles: list, fund: dict, news: list, market_data: dict) -> dict:
    """Data Agent: Collects and summarizes all raw data."""
    closes = [c["c"] for c in candles] if candles else []
    ret_30d = ((closes[-1] / closes[0] - 1) * 100) if len(closes) >= 2 else 0
    return {
        "symbol": symbol,
        "price": fund.get("price"),
        "day_change_pct": ((closes[-1] - closes[-2]) / closes[-2] * 100) if len(closes) >= 2 else 0,
        "return_30d": round(ret_30d, 2),
        "volume": fund.get("volume"),
        "week52_range": [fund.get("week52Low"), fund.get("week52High")],
        "news_count": len(news),
        "top_headlines": [n.get("title", "") for n in news[:5]],
        "market_data": market_data,
    }


async def run_bull_agent(data: dict, scores: Any) -> dict:
    """Bull Agent: Makes the strongest bullish case based on scores."""
    prompt = f"""You are the BULL analyst for {data['symbol']}. Present the strongest bullish case.
Use ONLY these deterministic scores (do not change them):
{json.dumps(_score_to_dict(scores), indent=2)}

Market data: {json.dumps(data, indent=2, default=str)}

Respond in JSON:
{{
  "thesis": "2-3 sentence core bull thesis",
  "catalysts": ["specific catalyst 1", "catalyst 2", "catalyst 3"],
  "price_target": <number>,
  "confidence_factors": ["factor driving the bullish view"],
  "strongest_argument": "single strongest point"
}}"""

    result = await llm_json([
        {"role": "system", "content": "You are a professional bull-case equity analyst. Be specific and data-driven. Return only JSON."},
        {"role": "user", "content": prompt},
    ], max_tokens=4000)

    return result if result else {"thesis": "Unable to generate bull case.", "catalysts": [], "price_target": data.get("price")}


async def run_bear_agent(data: dict, scores: Any) -> dict:
    """Bear Agent: Makes the strongest bearish case."""
    prompt = f"""You are the BEAR analyst for {data['symbol']}. Present the strongest bearish case.
Use ONLY these deterministic scores (do not change them):
{json.dumps(_score_to_dict(scores), indent=2)}

Market data: {json.dumps(data, indent=2, default=str)}

Respond in JSON:
{{
  "thesis": "2-3 sentence core bear thesis",
  "risks": ["specific risk 1", "risk 2", "risk 3"],
  "downside_target": <number>,
  "risk_factors": ["factor driving the bearish view"],
  "strongest_argument": "single strongest point"
}}"""

    result = await llm_json([
        {"role": "system", "content": "You are a professional bear-case equity analyst. Be specific and data-driven. Return only JSON."},
        {"role": "user", "content": prompt},
    ], max_tokens=4000)

    return result if result else {"thesis": "Unable to generate bear case.", "risks": []}


async def run_risk_agent(data: dict, scores: Any, bull: dict, bear: dict) -> dict:
    """Risk Agent: Assesses downside risk and volatility."""
    _dims = _score_attr(scores, "dimensions", {})
    # Safe extraction of dimension score
    def _dim_score(name):
        v = _dims.get(name)
        if v is None: return 50
        if isinstance(v, dict): return v.get("score", 50)
        return getattr(v, "score", 50)

    dim_scores = {k: _dim_score(k) for k in _dims}
    low_score_dims = sorted(dim_scores.items(), key=lambda x: x[1])[:3]
    _comp = _score_attr(scores, "overall", _score_attr(scores, "composite", 50))

    prompt = f"""You are the RISK analyst for {data['symbol']}. Assess key risks objectively.
Composite score: {_comp:.1f}/100 — Verdict: {_score_attr(scores, "verdict", "HOLD")}
Weakest dimensions: {json.dumps(low_score_dims)}

Respond in JSON:
{{
  "overall_risk": "LOW" | "MODERATE" | "HIGH" | "EXTREME",
  "max_drawdown_risk": "estimated worst-case decline %",
  "key_risks": ["risk 1", "risk 2", "risk 3"],
  "position_sizing": "suggested max portfolio allocation %",
  "stop_loss_level": <price number>,
  "risk_reward_ratio": <number>
}}"""

    result = await llm_json([
        {"role": "system", "content": "You are a quantitative risk manager. Return only JSON."},
        {"role": "user", "content": prompt},
    ], max_tokens=4000)

    return result if result else {"overall_risk": "MODERATE"}


def _dim_score_safe(scores, name, default=50):
    """Safely get a dimension score."""
    _dims = _score_attr(scores, "dimensions", {})
    v = _dims.get(name)
    if v is None: return default
    if isinstance(v, dict): return v.get("score", default)
    return getattr(v, "score", default)

def _dim_confidence_safe(scores, name, default=0.3):
    """Safely get a dimension confidence."""
    _dims = _score_attr(scores, "dimensions", {})
    v = _dims.get(name)
    if v is None: return default
    if isinstance(v, dict): return v.get("confidence", default)
    return getattr(v, "confidence", default)


async def run_compliance_agent(data: dict, scores: Any) -> dict:
    """Compliance Agent: Checks for flags and disclosures."""
    flags = []
    price = data.get("price", 0)
    ret_30d = data.get("return_30d", 0)

    if abs(ret_30d) > 20:
        flags.append(f"High 30-day volatility: {ret_30d:+.1f}%")
    if _dim_score_safe(scores, "technical") < 30:
        flags.append("Weak technical signals")
    if _dim_confidence_safe(scores, "fundamental") < 0.3:
        flags.append("Limited fundamental data — caution advised")

    tech_conf = _dim_confidence_safe(scores, "technical")
    return {
        "flags": flags,
        "disclaimer": (
            "This analysis is for informational and educational purposes only and does not constitute "
            "investment advice, a recommendation, or an offer to buy or sell any securities. "
            "StockGenius is not a registered investment advisor, broker-dealer, or financial planner "
            "under any jurisdiction. AI-generated scores and narratives may contain errors or inaccuracies. "
            "Past performance does not guarantee future results. All investments carry risk including "
            "the potential loss of principal. Investors should consult a licensed financial advisor. "
            "By using StockGenius, you acknowledge that investment decisions are made at your own risk."
        ),
        "data_quality": "high" if tech_conf > 0.5 else "medium" if tech_conf > 0.3 else "low",
        "model_disclosure": "Scores are computed deterministically from market data. LLM agents provide narrative interpretation only and do not alter scores.",
        "company": "StockGenius · Kopi Ai Agent Pte Ltd (Singapore)",
    }


async def run_judge_agent(
    symbol: str,
    scores: Any,
    data: dict,
    bull: dict,
    bear: dict,
    risk: dict,
    compliance: dict,
) -> dict:
    """Judge Agent: Synthesizes all agents into final report."""
    prompt = f"""You are the JUDGE — the final decision maker for {symbol} analysis.

DETERMINISTIC SCORES (these are FINAL — do not change):
{json.dumps(_score_to_dict(scores), indent=2)}

BULL CASE:
{json.dumps(bull, indent=2, default=str)}

BEAR CASE:
{json.dumps(bear, indent=2, default=str)}

RISK ASSESSMENT:
{json.dumps(risk, indent=2, default=str)}

Write the final executive summary. Be direct, no hedging.

Respond in JSON:
{{
  "executive_summary": "3-4 sentence punchy summary with clear opinion",
  "action_plan": "what the investor should do now",
  "key_levels": {{"support": <number>, "resistance": <number>}},
  "time_horizon": "short-term (1-3 months) | medium (6-12 months) | long-term (1-2 years)",
  "conviction_level": "HIGH" | "MEDIUM" | "LOW",
  "bottom_line": "one sentence conclusion"
}}"""

    result = await llm_json([
        {"role": "system", "content": "You are a senior portfolio manager giving the final verdict. Be decisive. Return only JSON."},
        {"role": "user", "content": prompt},
    ], max_tokens=4000)

    _comp = _score_attr(scores, "overall", _score_attr(scores, "composite", 50))
    _vdt = _score_attr(scores, "verdict", "HOLD")
    return result if result else {"executive_summary": f"{symbol} scores {_comp:.1f}/100. Verdict: {_vdt}"}


async def run_full_analysis(
    symbol: str,
    candles: list,
    fund: dict,
    news: list,
    market_data: dict,
    scores: Any,
) -> dict:
    """Run the complete multi-agent pipeline."""
    # Pipeline: Data → Bull → Bear → Risk → Compliance → Judge
    data_summary = await run_data_agent(symbol, candles, fund, news, market_data)

    # Bull and Bear run in parallel
    import asyncio
    bull, bear = await asyncio.gather(
        run_bull_agent(data_summary, scores),
        run_bear_agent(data_summary, scores),
    )

    risk = await run_risk_agent(data_summary, scores, bull, bear)
    compliance = await run_compliance_agent(data_summary, scores)
    judge = await run_judge_agent(symbol, scores, data_summary, bull, bear, risk, compliance)

    return {
        "symbol": symbol,
        "scores": _score_to_dict(scores),
        "agents": {
            "data": data_summary,
            "bull": bull,
            "bear": bear,
            "risk": risk,
            "compliance": compliance,
            "judge": judge,
        },
        "generated_at": data_summary.get("generated_at"),
    }
