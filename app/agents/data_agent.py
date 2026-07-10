"""
Data Agent — Fetches and assembles all market data for the pipeline.

This agent doesn't call the LLM. It gathers price data, fundamentals,
technical indicators, and assembles the AgentContext for downstream agents.
"""
from __future__ import annotations

import logging
from typing import Any

from app.agents.base import AgentContext, BaseAgent
from app.models.schemas import AgentResult, Fundamentals, TechnicalIndicators
from app.services.data_service import data_service

logger = logging.getLogger(__name__)


class DataAgent(BaseAgent):
    """Fetches price, fundamentals, news, and prepares context."""

    name = "data_agent"
    role = "data_gatherer"
    description = "Fetches all market data needed for analysis"

    async def gather(self, symbol: str) -> AgentContext:
        """
        Gather all data and build the context.

        This replaces the standard run() since DataAgent doesn't use LLM.
        """
        sym = symbol.upper()
        logger.info("DataAgent: gathering data for %s", sym)

        # Fetch chart + fundamentals in parallel
        chart_data = await data_service.get_chart(sym, period="3mo")
        fund_data = await data_service.get_fundamentals(sym)

        candles = chart_data.get("candles", [])
        closes = [c["c"] for c in candles if c.get("c")]
        meta = chart_data.get("meta", {})

        # Build fundamentals model
        tech_dict = fund_data.get("technical", {})
        tech = TechnicalIndicators(**tech_dict) if tech_dict else TechnicalIndicators()
        fundamentals = Fundamentals(
            symbol=sym,
            price=fund_data.get("price", 0),
            dayHigh=fund_data.get("dayHigh"),
            dayLow=fund_data.get("dayLow"),
            volume=fund_data.get("volume"),
            week52High=fund_data.get("week52High"),
            week52Low=fund_data.get("week52Low"),
            longName=fund_data.get("longName"),
            exchange=fund_data.get("exchange"),
            marketCap=fund_data.get("marketCap", "N/A"),
            pe=fund_data.get("pe", "N/A"),
            eps=fund_data.get("eps", "N/A"),
            revenue=fund_data.get("revenue", "N/A"),
            sector=fund_data.get("sector", "N/A"),
            industry=fund_data.get("industry", "N/A"),
            beta=fund_data.get("beta", "N/A"),
            divYield=fund_data.get("divYield", "N/A"),
            profitMargin=fund_data.get("profitMargin", "N/A"),
            description=fund_data.get("description", ""),
            technical=tech,
        )

        # Try to fetch news sentiment
        try:
            news_sentiment = await data_service.get_news_sentiment(sym)
        except Exception:
            news_sentiment = 0.0

        ctx = AgentContext(
            symbol=sym,
            fundamentals=fundamentals,
            candles=candles,
            closes=closes,
            raw_data={
                "meta": meta,
                "news_sentiment": news_sentiment,
                "fundamentals_raw": fund_data,
            },
        )

        logger.info("DataAgent: gathered %d candles for %s", len(closes), sym)
        return ctx

    # Abstract method implementations (DataAgent doesn't use these)

    def build_prompt(self, ctx: AgentContext) -> str:
        return "Data agent does not use LLM."

    def parse_response(self, content: str, ctx: AgentContext) -> AgentResult:
        return AgentResult(
            agent_name=self.name,
            content="Data gathered successfully",
            confidence=1.0,
            key_points=[f"Gathered {len(ctx.closes)} data points"],
        )

    def fallback(self, ctx: AgentContext) -> AgentResult:
        return AgentResult(
            agent_name=self.name,
            content="Data gathering fallback",
            confidence=0.3,
        )
