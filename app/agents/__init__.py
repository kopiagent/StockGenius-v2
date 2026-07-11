"""
StockGenius — Agent package init.
Exports the pipeline orchestrator.
"""
from app.agents.pipeline import run_full_analysis, run_data_agent, run_bull_agent, run_bear_agent, run_risk_agent, run_compliance_agent, run_judge_agent

# Alias for subagent router compatibility — wraps run_full_analysis
async def run_analysis_pipeline(symbol: str):
    """Single-arg entry point: gather data → score → run full agent pipeline."""
    import asyncio
    from app.services.data_service import data_service
    from app.scoring.engine import engine as scoring_engine

    sym = symbol.upper()

    # Gather data in parallel — now fetches real macro, options, and institutional data
    chart_task = data_service.get_chart(sym, period="3mo")
    fund_task = data_service.get_fundamentals(sym)
    news_task = data_service.get_news_sentiment(sym)
    macro_task = data_service.get_macro_data()
    options_task = data_service.get_options_data(sym)
    institution_task = data_service.get_institutional_data(sym)

    chart, fund, news_sent, macro_data, options_data, institution_data = await asyncio.gather(
        chart_task, fund_task, news_task, macro_task, options_task, institution_task
    )

    candles = chart.get("candles", []) if isinstance(chart, dict) else getattr(chart, "candles", [])
    closes = [c["c"] if isinstance(c, dict) else getattr(c, "c", 0) for c in candles]

    # Compute deterministic scores with REAL macro data
    composite = scoring_engine.compute({
        "closes": closes,
        "fundamentals": fund,
        "news_sentiment": news_sent,
        "macro": {
            "vix": macro_data.get("vix", 20.0),
            "tnx_10y": macro_data.get("tnx_10y", 4.0),
            "breadth": macro_data.get("breadth", 0.5),
        },
    })

    # Run agents with real data
    report = await run_full_analysis(
        sym, candles, fund,
        [{"title": "News sentiment", "sentiment": news_sent}],
        {
            "vix": macro_data.get("vix", 20.0),
            "tnx_10y": macro_data.get("tnx_10y", 4.0),
            "breadth": macro_data.get("breadth", 0.5),
        },
        composite,
    )
    # Normalize composite to dict for pipeline compatibility
    if hasattr(composite, 'model_dump'):
        report.setdefault('scores', composite.model_dump())
    elif hasattr(composite, 'to_dict'):
        report.setdefault('scores', composite.to_dict())

    # Attach options and institutional data to report
    report['options_data'] = options_data
    report['institutional_data'] = institution_data
    report['macro_data'] = macro_data

    return None, report  # match (ctx, report) tuple expected by router

__all__ = [
    "run_full_analysis",
    "run_analysis_pipeline",
    "run_data_agent",
    "run_bull_agent",
    "run_bear_agent",
    "run_risk_agent",
    "run_compliance_agent",
    "run_judge_agent",
]
