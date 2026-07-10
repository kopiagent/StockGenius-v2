"""
Base agent class for the StockGenius multi-agent pipeline.

Pipeline: Data → Bull → Bear → Risk → Compliance → Judge

The base agent provides:
  - Standardized context handling
  - LLM router access
  - Structured output (AgentResult)
  - Error handling with graceful degradation
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

from app.llm.router import LLMRouter, router as default_router
from app.models.schemas import (
    AgentResult,
    CompositeScore,
    Fundamentals,
)

logger = logging.getLogger(__name__)


@dataclass
class AgentContext:
    """Shared context passed through the agent pipeline."""
    symbol: str
    fundamentals: Optional[Fundamentals] = None
    candles: list[dict[str, Any]] = field(default_factory=list)
    closes: list[float] = field(default_factory=list)
    scoring: Optional[CompositeScore] = None
    raw_data: dict[str, Any] = field(default_factory=dict)
    # Results from prior agents
    prior_results: dict[str, AgentResult] = field(default_factory=dict)

    def add_result(self, name: str, result: AgentResult) -> None:
        """Add a prior agent's result to the context."""
        self.prior_results[name] = result


class BaseAgent(ABC):
    """
    Abstract base for all agents.

    Subclasses implement `build_prompt()` and `parse_response()`.
    The `run()` method orchestrates: prompt → LLM → parse → AgentResult.
    """

    name: str = "base"
    role: str = "analyst"
    description: str = ""

    def __init__(
        self,
        llm_router: Optional[LLMRouter] = None,
        temperature: float = 0.3,
    ) -> None:
        self.llm = llm_router or default_router
        self.temperature = temperature

    async def run(self, ctx: AgentContext) -> AgentResult:
        """
        Execute the agent.

        1. Build the prompt from context.
        2. Call LLM via router (with fallback).
        3. Parse the response into a structured result.
        4. On failure, produce a degraded-but-valid result.
        """
        try:
            prompt = self.build_prompt(ctx)
            response = await self.llm.complete(
                messages=[{"role": "user", "content": prompt}],
                system=self.system_prompt(),
                temperature=self.temperature,
                max_tokens=2000,
            )

            if not response.success:
                logger.warning("%s: LLM failed (%s), using fallback", self.name, response.error)
                return self.fallback(ctx)

            return self.parse_response(response.content, ctx)

        except Exception as e:
            logger.error("%s: Exception during run: %s", self.name, e, exc_info=True)
            return self.fallback(ctx)

    @abstractmethod
    def build_prompt(self, ctx: AgentContext) -> str:
        """Build the LLM prompt from the context."""
        ...

    def system_prompt(self) -> str:
        """System prompt for this agent. Override for customization."""
        return (
            "You are a professional US equity analyst. Be direct, specific, and data-driven. "
            "No hedging. State your position clearly. Use only the data provided."
        )

    @abstractmethod
    def parse_response(self, content: str, ctx: AgentContext) -> AgentResult:
        """Parse the LLM response into an AgentResult."""
        ...

    @abstractmethod
    def fallback(self, ctx: AgentContext) -> AgentResult:
        """Rule-based fallback when LLM is unavailable."""
        ...

    # ── Shared helpers ──────────────────────────────────────────────────

    def _format_scoring(self, scoring: Optional[CompositeScore]) -> str:
        """Format the composite scoring data for inclusion in prompts."""
        if not scoring:
            return "Scoring data unavailable."

        lines = [f"Composite Score: {scoring.overall}/100", ""]
        for attr in ["technical", "fundamental", "valuation", "news",
                      "sentiment", "macro", "options", "institution"]:
            dim = getattr(scoring, attr, None)
            if dim:
                lines.append(f"  {dim.label} ({attr}): {dim.score}/100 "
                             f"(confidence: {dim.confidence})")
                for f in dim.factors:
                    lines.append(f"    - {f.name}: {f.value} [{f.impact}] {f.detail}")
        return "\n".join(lines)

    def _format_fundamentals(self, fund: Optional[Fundamentals]) -> str:
        """Format fundamentals for prompt inclusion."""
        if not fund:
            return "Fundamentals unavailable."
        tech = fund.technical
        return (
            f"Stock: {fund.symbol} ({fund.longName or fund.symbol})\n"
            f"Price: ${fund.price}\n"
            f"52-Week Range: ${fund.week52Low or 'N/A'} - ${fund.week52High or 'N/A'}\n"
            f"P/E: {fund.pe} | EPS: {fund.eps}\n"
            f"Market Cap: {fund.marketCap} | Revenue: {fund.revenue}\n"
            f"Profit Margin: {fund.profitMargin} | Beta: {fund.beta}\n"
            f"Sector: {fund.sector} | Industry: {fund.industry}\n"
            f"Technical: RSI={tech.rsi}, MA20={tech.ma20}, MA50={tech.ma50}, "
            f"MACD={tech.macd}, Boll=[{tech.boll_lower}, {tech.boll_upper}]"
        )

    def _format_closes(self, closes: list[float], n: int = 30) -> str:
        """Format recent closing prices."""
        if not closes:
            return "Price data unavailable."
        recent = closes[-n:]
        ret = ((recent[-1] / recent[0] - 1) * 100) if len(recent) >= 2 and recent[0] else 0
        return (
            f"Last {len(recent)} closes: {recent}\n"
            f"Period return: {ret:+.1f}%"
        )
