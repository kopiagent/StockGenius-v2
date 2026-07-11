"""
Compliance Agent — Runs regulatory and risk compliance checks.

Ensures all analyses include required disclaimers, risk disclosures,
and comply with financial advisory regulations.
"""
from __future__ import annotations

import logging

from app.agents.base import AgentContext, BaseAgent
from app.models.schemas import AgentResult

logger = logging.getLogger(__name__)

REQUIRED_DISCLAIMERS = [
    "This analysis is for informational and educational purposes only and does not constitute investment advice, a recommendation, or an offer to buy or sell any securities.",
    "Past performance does not guarantee future results. All investments carry risk, including the potential loss of principal.",
    "Investors should conduct their own due diligence and consult a licensed financial advisor before making investment decisions.",
    "StockGenius is not a registered investment advisor, broker-dealer, or financial planner under any jurisdiction.",
    "AI-generated scores and narratives are based on publicly available data and algorithmic models. They may contain errors, biases, or inaccuracies.",
    "Market data may be delayed or inaccurate. Real-time quotes should be verified with your brokerage.",
    "Options, leveraged ETFs, and short-selling involve additional risks and may not be suitable for all investors.",
    "By using StockGenius, you acknowledge that any investment decisions are made at your own risk.",
]


class ComplianceAgent(BaseAgent):
    """Runs compliance checks on the analysis."""

    name = "compliance_agent"
    role = "compliance"
    description = "Ensures regulatory compliance and proper disclaimers"

    # Compliance doesn't need LLM — it's deterministic rule-checking
    async def run(self, ctx: AgentContext) -> AgentResult:
        """Run compliance checks."""
        passed = True
        warnings: list[str] = []

        # Check 1: Symbol is valid
        if not ctx.symbol or len(ctx.symbol) > 10:
            passed = False
            warnings.append("Invalid symbol format")

        # Check 2: Sufficient data
        if len(ctx.closes) < 5:
            warnings.append("Insufficient price data for reliable analysis")

        # Check 3: Scoring data present
        if not ctx.scoring:
            warnings.append("Scoring data missing — analysis quality reduced")

        # Check 4: No insider trading signals
        if ctx.scoring and ctx.scoring.institution:
            insider = ctx.raw_data.get("institution", {})
            if abs(insider.get("insider_net", 0)) > 100:
                warnings.append("Significant insider activity detected — note in report")

        # Check 5: Penny stock warning
        if ctx.fundamentals and ctx.fundamentals.price < 5:
            warnings.append("Penny stock — elevated risk of manipulation")

        # Check 6: Ensure disclaimers
        disclaimers = REQUIRED_DISCLAIMERS.copy()

        return AgentResult(
            agent_name=self.name,
            content=(
                f"Compliance check: {'PASSED' if passed else 'FAILED'}. "
                f"Warnings: {len(warnings)} "
                + (f"({'; '.join(warnings)})" if warnings else "")
            ),
            score_adjustment=0.0,  # Compliance doesn't change scores
            confidence=1.0,
            risks=warnings,
            key_points=disclaimers,
            metadata={
                "passed": passed,
                "warnings": warnings,
                "disclaimers": disclaimers,
            },
        )

    def build_prompt(self, ctx: AgentContext) -> str:
        return "Compliance agent does not use LLM."

    def parse_response(self, content: str, ctx: AgentContext) -> AgentResult:
        return AgentResult(agent_name=self.name, content=content, confidence=1.0)

    def fallback(self, ctx: AgentContext) -> AgentResult:
        return AgentResult(
            agent_name=self.name,
            content="Compliance fallback passed",
            confidence=1.0,
            key_points=REQUIRED_DISCLAIMERS,
            metadata={"passed": True, "warnings": []},
        )
