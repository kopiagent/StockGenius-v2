"""
Market data router — quotes, charts, fundamentals, screener, signals.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query

from app.config import settings
from app.models.schemas import ChartResponse, MarketOverview, Quote, ScreenerResult
from app.services.data_service import data_service

router = APIRouter()


@router.get("/market-overview", response_model=MarketOverview)
async def market_overview() -> MarketOverview:
    """Indices + watchlist summary."""
    indices = await data_service.get_quotes(list(settings.INDICES.keys()))
    stocks = await data_service.get_quotes(settings.DEFAULT_WATCHLIST)
    return MarketOverview(
        indices=indices,
        watchlist=stocks,
        updated=datetime.now(timezone.utc).isoformat(),
    )


@router.get("/quote/{symbol}", response_model=Quote)
async def get_quote(symbol: str) -> Quote:
    """Get a real-time quote for a single symbol."""
    quote = await data_service.get_quote(symbol)
    if not quote:
        raise HTTPException(404, f"Symbol '{symbol}' not found")
    return Quote(**quote)


@router.get("/chart/{symbol}", response_model=ChartResponse)
async def get_chart(
    symbol: str,
    period: str = Query("1mo", description="1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y, max"),
    interval: str = Query("1d", description="1m, 5m, 15m, 1h, 1d, 1wk, 1mo"),
) -> ChartResponse:
    """Get chart/candlestick data."""
    data = await data_service.get_chart(symbol.upper(), period, interval)
    return ChartResponse(**data)


@router.get("/fundamentals/{symbol}")
async def get_fundamentals(symbol: str) -> dict:
    """Get fundamentals and technical indicators."""
    return await data_service.get_fundamentals(symbol.upper())


@router.get("/screener", response_model=ScreenerResult)
async def screener(
    sector: str | None = None,
    min_price: float = 0,
    max_price: float = 10000,
    sort: str = "pct",
) -> ScreenerResult:
    """Stock screener across major US stocks."""
    all_stocks = settings.DEFAULT_WATCHLIST + [
        "GOOGL", "JPM", "V", "JNJ", "WMT", "PG", "UNH", "HD",
        "MA", "DIS", "NFLX", "BAC", "XOM", "CVX", "PFE", "KO",
        "PEP", "INTC", "AMD", "CRM",
    ]
    quotes = await data_service.get_quotes(all_stocks)

    filtered = [
        q for q in quotes
        if min_price <= q.get("price", 0) <= max_price
    ]

    reverse = sort in ("pct", "price", "change")
    filtered.sort(key=lambda x: x.get(sort, 0), reverse=reverse)

    return ScreenerResult(total=len(filtered), stocks=[Quote(**q) for q in filtered])


@router.get("/signals")
async def signals() -> dict:
    """Market-wide signals — detects momentum surges and breadth."""
    quotes = await data_service.get_quotes(
        settings.DEFAULT_WATCHLIST + ["GOOGL", "AMD", "NFLX"]
    )

    signal_list = []
    for q in quotes:
        pct = q.get("pct", 0)
        if pct > 5:
            signal_list.append({
                "symbol": q["symbol"], "type": "BULLISH",
                "signal": f"Momentum surge +{pct:.1f}%", "severity": "HIGH",
            })
        elif pct < -5:
            signal_list.append({
                "symbol": q["symbol"], "type": "BEARISH",
                "signal": f"Sharp drop {pct:.1f}%", "severity": "HIGH",
            })

    avg_pct = sum(q["pct"] for q in quotes) / len(quotes) if quotes else 0
    sentiment = "GREED" if avg_pct > 1 else "FEAR" if avg_pct < -1 else "NEUTRAL"
    breadth = f"{sum(1 for q in quotes if q['pct'] > 0)}/{len(quotes)} green"

    return {"signals": signal_list[:10], "sentiment": sentiment, "breadth": breadth}
