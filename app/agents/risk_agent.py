"""
Risk Agent — Quantifies risk across multiple dimensions.

Assesses volatility, drawdown risk, beta-adjusted market risk,
liquidity risk, and concentration risk.
"""
from __future__ import annotations

import logging
import math

from app.agents.base import AgentContext, BaseAgent
from app.models.schemas import AgentResult

logger = logging.getLogger(__name__)


class RiskAgent(BaseAgent):
    """Assesses overall risk profile."""

    name = "risk_agent"
    role = "risk"
    description = "Quantifies risk across multiple dimensions"

    def system_prompt(self) -> str:
        return (
            "You are a quantitative risk analyst. Assess the risk profile of this stock "
            "objectively. Consider volatility, drawdown potential, beta risk, liquidity, "
            "and fundamental risks. Classify overall risk as LOW, MODERATE, HIGH, or EXTREME. "
            "Be concise and specific."
        )

    def build_prompt(self, ctx: AgentContext) -> str:
        scoring_str = self._format_scoring(ctx.scoring)
        fund_str = self._format_fundamentals(ctx.fundamentals)

        # Compute volatility from closes
        vol_metrics = self._compute_volatility(ctx.closes)

        return (
            f"RISK ASSESSMENT: {ctx.symbol}\n\n"
            f"SCORES:\n{scoring_str}\n\n"
            f"FUNDAMENTALS:\n{fund_str}\n\n"
            f"COMPUTED RISK METRICS:\n{vol_metrics}\n\n"
            f"Provide:\n"
            f"1. Risk classification: LOW / MODERATE / HIGH / EXTREME\n"
            f"2. Top 2 risk factors (bullet list)\n"
            f"3. Maximum recommended position size (% of portfolio)"
        )

    def _compute_volatility(self, closes: list[float]) -> str:
        """Compute volatility metrics from closing prices."""
        if len(closes) < 20:
            return "Insufficient data for volatility calculation."

        # Daily returns
        returns = [(closes[i] / closes[i - 1] - 1) for i in range(1, len(closes)) if closes[i - 1] > 0]

        if not returns:
            return "Insufficient data for returns calculation."

        # Annualized volatility
        daily_vol = math.sqrt(sum(r ** 2 for r in returns) / len(returns) - (sum(returns) / len(returns)) ** 2)
        annual_vol = daily_vol * math.sqrt(252)

        # Max drawdown
        peak = closes[0]
        max_dd = 0.0
        for c in closes:
            if c > peak:
                peak = c
            dd = (peak - c) / peak if peak > 0 else 0
            if dd > max_dd:
                max_dd = dd

        # Sharpe-like ratio (assume 0 risk-free for simplicity)
        avg_return = sum(returns) / len(returns) * 252
        sharpe = avg_return / (annual_vol) if annual_vol > 0 else 0

        return (
            f"Annualized Volatility: {annual_vol:.1%}\n"
            f"Max Drawdown: {max_dd:.1%}\n"
            f"Avg Annual Return: {avg_return:.1%}\n"
            f"Sharpe-like Ratio: {sharpe:.2f}"
        )

    def parse_response(self, content: str, ctx: AgentContext) -> AgentResult:
        """Parse risk assessment."""
        lines = content.strip().split("\n")
        risk_factors = []
        risk_class = "MODERATE"
        for line in lines:
            line_lower = line.strip().lower()
            if "extreme" in line_lower:
                risk_class = "EXTREME"
            elif "high" in line_lower and "risk" in line_lower:
                risk_class = "HIGH"
            elif "low" in line_lower and "risk" in line_lower:
                risk_class = "LOW"
            elif line.strip().startswith(("-", "•", "*")):
                risk_factors.append(line.strip().lstrip("-•* "))

        # Compute score adjustment from risk class
        risk_penalty = {"LOW": 2.0, "MODERATE": 0.0, "HIGH": -3.0, "EXTREME": -8.0}
        score_adj = risk_penalty.get(risk_class, 0.0)

        return AgentResult(
            agent_name=self.name,
            content=content,
            score_adjustment=score_adj,
            confidence=0.65,
            risks=risk_factors[:3],
            metadata={"risk_class": risk_class},
        )

    def fallback(self, ctx: AgentContext) -> AgentResult:
        """Rule-based risk assessment."""
        risk_class = "MODERATE"
        risk_factors = []

        if ctx.closes and len(ctx.closes) >= 20:
            vol_str = self._compute_volatility(ctx.closes)
            if "Annualized Volatility:" in vol_str:
                vol_pct = float(vol_str.split("Annualized Volatility: ")[1].split("%")[0]) / 100
                if vol_pct > 0.5:
                    risk_class = "HIGH"
                    risk_factors.append(f"High volatility ({vol_pct:.0%} annualized)")
                elif vol_pct > 0.3:
                    risk_class = "MODERATE"
                    risk_factors.append(f"Moderate volatility ({vol_pct:.0%} annualized)")

        if ctx.fundamentals and ctx.fundamentals.beta:
            try:
                beta = float(ctx.fundamentals.beta)
                if beta > 1.5:
                    risk_factors.append(f"High beta ({beta:.2f})")
                    if risk_class == "MODERATE":
                        risk_class = "HIGH"
            except (ValueError, TypeError):
                pass

        risk_penalty = {"LOW": 2.0, "MODERATE": 0.0, "HIGH": -3.0, "EXTREME": -8.0}
        score_adj = risk_penalty.get(risk_class, 0.0)

        return AgentResult(
            agent_name=self.name,
            content=f"Risk classification: {risk_class}. Key risks: {', '.join(risk_factors) if risk_factors else 'standard market risk'}.",
            score_adjustment=score_adj,
            confidence=0.5,
            risks=risk_factors or ["Market volatility", "Sector risk"],
            metadata={"risk_class": risk_class},
        )
