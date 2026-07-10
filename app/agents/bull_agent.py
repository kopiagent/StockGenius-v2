"""
Bull Agent — Constructs the bullish investment case.

Uses the deterministic scoring output and market data to build
the strongest possible argument for buying the stock.
"""
from __future__ import annotations

import logging

from app.agents.base import AgentContext, BaseAgent
from app.models.schemas import AgentResult

logger = logging.getLogger(__name__)


class BullAgent(BaseAgent):
    """Builds the bull case for a stock."""

    name = "bull_agent"
    role = "bull"
    description = "Constructs the strongest bullish argument"

    def system_prompt(self) -> str:
        return (
            "You are a buy-side bull analyst. Your job is to build the STRONGEST possible "
            "bull case for this stock using the data provided. Be specific, cite numbers, "
            "and identify 2-3 key catalysts. Do not hedge — commit to your thesis. "
            "Keep it concise: 3-4 sentences maximum."
        )

    def build_prompt(self, ctx: AgentContext) -> str:
        scoring_str = self._format_scoring(ctx.scoring)
        fund_str = self._format_fundamentals(ctx.fundamentals)
        price_str = self._format_closes(ctx.closes)

        # Highlight positive scoring factors
        positive_factors = []
        if ctx.scoring:
            for attr in ["technical", "fundamental", "valuation", "news",
                         "sentiment", "macro", "options", "institution"]:
                dim = getattr(ctx.scoring, attr, None)
                if dim and dim.score >= 60:
                    for f in dim.factors:
                        if f.impact == "positive":
                            positive_factors.append(f"- {dim.label}: {f.name} = {f.value} ({f.detail})")

        return (
            f"Analyze: {ctx.symbol}\n\n"
            f"DETERMINISTIC SCORES (these are computed by pure math — use them as your anchor):\n"
            f"{scoring_str}\n\n"
            f"FUNDAMENTALS:\n{fund_str}\n\n"
            f"PRICE ACTION:\n{price_str}\n\n"
            f"BULLISH SIGNALS FROM SCORING:\n"
            + ("\n".join(positive_factors) if positive_factors else "No strong bullish signals.") +
            "\n\nProvide:\n"
            "1. A concise bull thesis (2-3 sentences)\n"
            "2. Key catalysts (bullet list, max 3)\n"
            "3. Suggested price target (3-month and 1-year)"
        )

    def parse_response(self, content: str, ctx: AgentContext) -> AgentResult:
        """Parse the LLM response into a structured bull case."""
        # Extract key points from content
        lines = content.strip().split("\n")
        key_points = []
        for line in lines:
            line = line.strip()
            if line.startswith(("-", "•", "*")) or (len(line) > 0 and line[0].isdigit() and "." in line[:3]):
                key_points.append(line.lstrip("-•*0123456789. "))

        # Score adjustment: positive factors add small bonus
        score_adj = 0.0
        if ctx.scoring:
            high_scores = sum(
                1 for attr in ["technical", "fundamental", "valuation", "sentiment"]
                if getattr(ctx.scoring, attr, None) and getattr(ctx.scoring, attr).score >= 65
            )
            score_adj = min(high_scores * 1.5, 5.0)

        return AgentResult(
            agent_name=self.name,
            content=content,
            score_adjustment=score_adj,
            confidence=0.7,
            key_points=key_points[:5],
        )

    def fallback(self, ctx: AgentContext) -> AgentResult:
        """Rule-based bull case when LLM is unavailable."""
        score = ctx.scoring.overall if ctx.scoring else 50
        fund = ctx.fundamentals
        points = []
        if fund:
            if isinstance(fund.pe, (int, float)) and fund.pe and fund.pe < 25:
                points.append(f"Attractive P/E of {fund.pe}")
            if ctx.closes:
                ret = (ctx.closes[-1] / ctx.closes[0] - 1) * 100 if ctx.closes[0] else 0
                points.append(f"Recent return {ret:+.1f}%")

        content = (
            f"Bull case for {ctx.symbol}: Composite score {score}/100. "
            f"Positive factors: {', '.join(points) if points else 'momentum and valuation metrics'}. "
            f"Catalysts: next earnings, sector trends, potential upside."
        )

        return AgentResult(
            agent_name=self.name,
            content=content,
            score_adjustment=min(score * 0.05, 3.0),
            confidence=0.4,
            key_points=points or ["Composite score above average", "Growth potential"],
        )
