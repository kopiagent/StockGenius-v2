"""Reports router — generate formatted analysis reports."""
from __future__ import annotations

import logging

from fastapi import APIRouter

from app.agents import run_analysis_pipeline
from app.models.schemas import ReportRequest, ReportResponse

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/reports", response_model=ReportResponse)
async def generate_report(req: ReportRequest) -> ReportResponse:
    """
    Generate a formatted analysis report.

    Supports JSON and Markdown formats.
    """
    from datetime import datetime, timezone

    ctx, report = await run_analysis_pipeline(req.symbol)

    if req.format == "markdown":
        content = _to_markdown(report)
    else:
        content = report.model_dump_json(indent=2)

    return ReportResponse(
        symbol=req.symbol.upper(),
        format=req.format,
        content=content,
        generated_at=datetime.now(timezone.utc).isoformat(),
    )


@router.get("/reports/{symbol}/markdown")
async def get_markdown_report(symbol: str) -> dict:
    """Get a quick markdown report for a symbol."""
    ctx, report = await run_analysis_pipeline(symbol)
    return {"symbol": symbol.upper(), "report": _to_markdown(report)}


def _to_markdown(report) -> str:
    """Convert an AnalysisReport to a formatted markdown string."""
    lines = [
        f"# StockGenius Analysis: {report.symbol}",
        f"\n**Verdict: {report.verdict.value}**",
        f"**Composite Score:** {report.composite_score:.1f}/100",
        f"**Confidence:** {report.confidence:.0%}",
        f"**Generated:** {report.generated_at}",
        f"\n---\n",
        "## Price Targets",
        f"- 3-Month: ${report.price_target_3m}" if report.price_target_3m else "- 3-Month: N/A",
        f"- 1-Year: ${report.price_target_1y}" if report.price_target_1y else "- 1-Year: N/A",
        "\n## Scoring Breakdown",
        f"| Dimension | Score | Confidence |",
        f"|-----------|-------|------------|",
    ]

    for attr in ["technical", "fundamental", "valuation", "news",
                 "sentiment", "macro", "options", "institution"]:
        dim = getattr(report.scoring, attr, None)
        if dim:
            lines.append(f"| {dim.label} | {dim.score} | {dim.confidence} |")

    lines.extend([
        "\n## Bull Case",
        f"{report.bull_case.content}",
        "\n## Bear Case",
        f"{report.bear_case.content}",
        "\n## Risk Assessment",
        f"{report.risk_assessment.content}",
        "\n## Judge Summary",
        f"{report.judge_summary.content}",
        "\n## Compliance",
        f"{report.compliance.content}",
        "\n---",
        "\n*This analysis is for informational purposes only and does not constitute investment advice.*",
        "*Past performance does not guarantee future results.*",
    ])

    return "\n".join(lines)
