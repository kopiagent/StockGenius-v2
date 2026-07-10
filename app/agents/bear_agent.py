"""
Bear Agent — Constructs the bearish risk case.

Uses the deterministic scoring output and market data to build
the strongest possible argument against the stock.
"""
from __future__ import annotations

import logging

from app.agents.base import AgentContext, BaseAgent
from app.models.schemas import AgentResult

logger = logging.getLogger(__name__)


class BearAgent(BaseAgent):
    """Builds the bear case for a stock."""

    name = "bear_agent"
    role = "bear"
    description = "Constructs the strongest bearish argument"

    def system_prompt(self) -> str:
        return (
            "You are a sell-side bear analyst. Your job is to build the STRONGEST possible "
            "bear case against this stock using the data provided. Identify the key risks, "
            "valuation concerns, and potential downside scenarios. Be specific, cite numbers. "
            "Keep it concise: 3-4 sentences maximum."
        )

    def build_prompt(self, ctx: AgentContext) -> str:
        scoring_str = self._format_scoring(ctx.scoring)
        fund_str = self._format_fundamentals(ctx.fundamentals)
        price_str = self._format_closes(ctx.closes)

        # Highlight negative scoring factors
        negative_factors = []
        if ctx.scoring:
            for attr in ["technical", "fundamental", "valuation", "news",
                         "sentiment", "macro", "options", "institution"]:
                dim = getattr(ctx.scoring, attr, None)
                if dim and dim.score <= 40:
                    for f in dim.factors:
                        if f.impact == "negative":
                            negative_factors.append(f"- {dim.label}: {f.name} = {f.value} ({f.detail})")

        return (
            f"Analyze: {ctx.symbol}\n\n"
            f"DETERMINISTIC SCORES:\n{scoring_str}\n\n"
            f"FUNDAMENTALS:\n{fund_str}\n\n"
            f"PRICE ACTION:\n{price_str}\n\n"
            f"BEARISH SIGNALS FROM SCORING:\n"
            + ("\n".join(negative_factors) if negative_factors else "No strong bearish signals.") +
            "\n\nProvide:\n"
            "1. A concise bear thesis (2-3 sentences)\n"
            "2. Key risks (bullet list, max 3)\n"
            "3. Downside scenario / worst case"
        )

    def parse_response(self, content: str, ctx: AgentContext) -> AgentResult:
        """Parse the LLM response into a structured bear case."""
        lines = content.strip().split("\n")
        risks = []
        for line in lines:
            line = line.strip()
            if line.startswith(("-", "•", "*")) or (len(line) > 0 and line[0].isdigit() and "." in line[:3]):
                risks.append(line.lstrip("-•*0123456789. "))

        # Score adjustment: negative factors reduce score
        score_adj = 0.0
        if ctx.scoring:
            low_scores = sum(
                1 for attr in ["technical", "fundamental", "valuation", "macro"]
                if getattr(ctx.scoring, attr, None) and getattr(ctx.scoring, attr).score <= 35
            )
            score_adj = -min(low_scores * 1.5, 5.0)

        return AgentResult(
            agent_name=self.name,
            content=content,
            score_adjustment=score_adj,
            confidence=0.7,
            risks=risks[:5],
            key_points=risks[:5],
        )

    def fallback(self, ctx: AgentContext) -> AgentResult:
        """Rule-based bear case."""
        score = ctx.scoring.overall if ctx.scoring else 50
        fund = ctx.fundamentals
        risks = []
        if fund:
            if isinstance(fund.pe, (int, float)) and fund.pe and fund.pe > 50:
                risks.append(f"High P/E of {fund.pe} suggests stretched valuation")
            if fund.beta and isinstance(fund.beta, (int, float)) and fund.beta > 1.5:
                risks.append(f"High beta ({fund.beta}) amplifies market risk")
        if ctx.closes and len(ctx.closes) >= 2:
            ret = (ctx.closes[-1] / ctx.closes[0] - 1) * 100 if ctx.closes[0] else 0
            if ret < -10:
                risks.append(f"Recent decline of {ret:.1f}%")

        content = (
            f"Bear case for {ctx.symbol}: Composite score {score}/100. "
            f"Key risks: {', '.join(risks) if risks else 'valuation, market risk, sector headwinds'}. "
            f"Downside: further 10-20% decline if bearish thesis plays out."
        )

        return AgentResult(
            agent_name=self.name,
            content=content,
            score_adjustment=-min((100 - score) * 0.05, 3.0),
            confidence=0.4,
            risks=risks or ["Market volatility", "Valuation compression", "Sector rotation"],
            key_points=risks,
        )
