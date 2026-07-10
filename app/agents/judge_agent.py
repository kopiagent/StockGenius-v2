"""
Judge Agent — Final verdict combining scoring + all agent outputs.

The Judge receives the deterministic scores, bull/bear/risk/compliance
agent outputs, and produces the final AnalysisReport.

IMPORTANT: The Judge LLM EXPLAINS the verdict but the verdict itself
is derived from the deterministic composite score, not the LLM.
"""
from __future__ import annotations

import logging
from typing import Optional

from app.agents.base import AgentContext, BaseAgent
from app.models.schemas import AgentResult, AnalysisReport, Verdict

logger = logging.getLogger(__name__)


class JudgeAgent(BaseAgent):
    """Combines all evidence into a final verdict."""

    name = "judge_agent"
    role = "judge"
    description = "Final verdict combining all scores and agents"

    def system_prompt(self) -> str:
        return (
            "You are the Chief Investment Officer making the final call. "
            "Synthesize the bull case, bear case, risk assessment, and deterministic scores "
            "into a clear, actionable verdict. State your position in 2-3 sentences. "
            "The scores are computed by pure math — you cannot override them, only explain them. "
            "Be decisive. No waffling."
        )

    def build_prompt(self, ctx: AgentContext) -> str:
        scoring_str = self._format_scoring(ctx.scoring)
        verdict_hint = self._verdict_from_score(ctx.scoring.overall if ctx.scoring else 50)

        bull = ctx.prior_results.get("bull_agent")
        bear = ctx.prior_results.get("bear_agent")
        risk = ctx.prior_results.get("risk_agent")
        comp = ctx.prior_results.get("compliance_agent")

        bull_str = bull.content if bull else "N/A"
        bear_str = bear.content if bear else "N/A"
        risk_str = risk.content if risk else "N/A"
        comp_str = comp.content if comp else "N/A"

        return (
            f"FINAL JUDGMENT: {ctx.symbol}\n\n"
            f"DETERMINISTIC COMPOSITE SCORE: {ctx.scoring.overall if ctx.scoring else 50}/100\n"
            f"SUGGESTED VERDICT (from score): {verdict_hint.value}\n\n"
            f"BULL CASE:\n{bull_str}\n\n"
            f"BEAR CASE:\n{bear_str}\n\n"
            f"RISK ASSESSMENT:\n{risk_str}\n\n"
            f"COMPLIANCE:\n{comp_str}\n\n"
            f"FULL SCORING BREAKDOWN:\n{scoring_str}\n\n"
            f"Provide:\n"
            f"1. Executive summary (2-3 sentences with clear opinion)\n"
            f"2. Key rationale (why this verdict)\n"
            f"3. What would change your mind (monitoring triggers)"
        )

    def parse_response(self, content: str, ctx: AgentContext) -> AgentResult:
        """Parse the judge's final summary."""
        # The verdict is DETERMINISTIC — derived from score, not from LLM text
        final_score = ctx.scoring.overall if ctx.scoring else 50
        verdict = self._verdict_from_score(final_score)

        # Collect score adjustments from agents
        total_adj = 0.0
        for name, result in ctx.prior_results.items():
            total_adj += result.score_adjustment

        adjusted_score = max(0, min(100, final_score + total_adj))

        return AgentResult(
            agent_name=self.name,
            content=content,
            score_adjustment=total_adj,
            confidence=min(0.95, 0.5 + abs(adjusted_score - 50) / 100),
            metadata={
                "final_verdict": verdict.value,
                "final_score": round(adjusted_score, 2),
                "raw_score": final_score,
            },
        )

    def fallback(self, ctx: AgentContext) -> AgentResult:
        """Deterministic fallback — verdict is pure math."""
        score = ctx.scoring.overall if ctx.scoring else 50
        verdict = self._verdict_from_score(score)

        total_adj = sum(r.score_adjustment for r in ctx.prior_results.values())
        adjusted = max(0, min(100, score + total_adj))

        # Price targets from score
        price = ctx.fundamentals.price if ctx.fundamentals and ctx.fundamentals.price else 100
        delta_3m = (adjusted - 50) / 200
        delta_1y = (adjusted - 50) / 100

        content = (
            f"Verdict: {verdict.value}. Score: {adjusted:.1f}/100. "
            f"3-month target: ${price * (1 + delta_3m):.2f}. "
            f"1-year target: ${price * (1 + delta_1y):.2f}. "
            f"This is a rule-based fallback assessment."
        )

        return AgentResult(
            agent_name=self.name,
            content=content,
            score_adjustment=total_adj,
            confidence=0.5,
            metadata={
                "final_verdict": verdict.value,
                "final_score": round(adjusted, 2),
                "price_target_3m": round(price * (1 + delta_3m), 2),
                "price_target_1y": round(price * (1 + delta_1y), 2),
            },
        )

    @staticmethod
    def _verdict_from_score(score: float) -> Verdict:
        """Map a 0-100 score to a verdict."""
        if score >= 75:
            return Verdict.STRONG_BUY
        elif score >= 60:
            return Verdict.BUY
        elif score >= 40:
            return Verdict.HOLD
        elif score >= 25:
            return Verdict.SELL
        else:
            return Verdict.STRONG_SELL

    def build_report(self, ctx: AgentContext, judge_result: AgentResult) -> AnalysisReport:
        """
        Assemble the final AnalysisReport from all agent outputs.

        This is called after the Judge agent runs.
        """
        scoring = ctx.scoring
        if not scoring:
            raise ValueError("Scoring data required to build report")

        # Apply all score adjustments
        total_adj = sum(
            r.score_adjustment for r in ctx.prior_results.values()
        ) + judge_result.score_adjustment
        final_score = max(0, min(100, scoring.overall + total_adj))
        verdict = self._verdict_from_score(final_score)

        # Price targets
        price = ctx.fundamentals.price if ctx.fundamentals and ctx.fundamentals.price else 100
        delta_3m = (final_score - 50) / 200
        delta_1y = (final_score - 50) / 100

        meta = judge_result.metadata

        return AnalysisReport(
            symbol=ctx.symbol,
            verdict=verdict,
            composite_score=round(final_score, 1),
            confidence=judge_result.confidence,
            price_target_3m=meta.get("price_target_3m", round(price * (1 + delta_3m), 2)),
            price_target_1y=meta.get("price_target_1y", round(price * (1 + delta_1y), 2)),
            scoring=scoring,
            bull_case=ctx.prior_results.get("bull_agent", AgentResult(
                agent_name="bull_agent", content="N/A", confidence=0.0)),
            bear_case=ctx.prior_results.get("bear_agent", AgentResult(
                agent_name="bear_agent", content="N/A", confidence=0.0)),
            risk_assessment=ctx.prior_results.get("risk_agent", AgentResult(
                agent_name="risk_agent", content="N/A", confidence=0.0)),
            compliance=ctx.prior_results.get("compliance_agent", AgentResult(
                agent_name="compliance_agent", content="N/A", confidence=0.0)),
            judge_summary=judge_result,
            fundamentals=ctx.fundamentals,
            candles=[],  # Converted downstream if needed
        )
