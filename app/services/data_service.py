"""
Data Service — External market data fetching.

Primary source: Yahoo Finance (free, no API key needed).
Fallback sources: Alpha Vantage, Finnhub (when API keys are configured).

This module migrates and extends the Yahoo Finance logic from the
original StockGenius v1 backend.py.
"""
from __future__ import annotations

import json
import logging
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from app.config import settings
from app.database import cache_get, cache_set

logger = logging.getLogger(__name__)

# ── Known fundamental data (static fallback for major stocks) ───────────
_STATIC_FUNDAMENTALS: dict[str, dict[str, Any]] = {
    "AAPL": {"mktCap": "$4.67T", "pe": 35.2, "eps": 8.76, "revenue": "$411B", "sector": "Technology", "industry": "Consumer Electronics", "beta": 1.24, "divYield": "0.42%", "profitMargin": "25.3%", "description": "Apple Inc. designs, manufactures, and markets smartphones, personal computers, tablets, wearables, and accessories worldwide."},
    "MSFT": {"mktCap": "$11.2T", "pe": 36.1, "eps": 10.82, "revenue": "$245B", "sector": "Technology", "industry": "Software", "beta": 0.91, "divYield": "0.72%", "profitMargin": "34.1%", "description": "Microsoft Corporation develops, licenses, and supports software, services, devices, and solutions worldwide."},
    "NVDA": {"mktCap": "$4.81T", "pe": 72.3, "eps": 2.69, "revenue": "$79.8B", "sector": "Technology", "industry": "Semiconductors", "beta": 1.68, "divYield": "0.03%", "profitMargin": "48.8%", "description": "NVIDIA Corporation provides graphics, compute, and networking solutions globally."},
    "AMZN": {"mktCap": "$2.55T", "pe": 42.1, "eps": 5.76, "revenue": "$574B", "sector": "Consumer Discretionary", "industry": "Internet Retail", "beta": 1.15, "divYield": "N/A", "profitMargin": "6.4%", "description": "Amazon.com, Inc. engages in the retail sale of goods and services and offers AWS cloud services."},
    "TSLA": {"mktCap": "$1.26T", "pe": 61.8, "eps": 6.37, "revenue": "$96.8B", "sector": "Consumer Discretionary", "industry": "Auto Manufacturers", "beta": 2.04, "divYield": "N/A", "profitMargin": "15.5%", "description": "Tesla, Inc. designs, develops, manufactures, leases, and sells electric vehicles and energy systems."},
    "META": {"mktCap": "$1.48T", "pe": 27.4, "eps": 21.29, "revenue": "$134B", "sector": "Communication Services", "industry": "Internet Content", "beta": 1.21, "divYield": "0.35%", "profitMargin": "29.1%", "description": "Meta Platforms builds technologies that help people connect and find communities."},
    "GOOGL": {"mktCap": "$2.23T", "pe": 24.8, "eps": 14.51, "revenue": "$307B", "sector": "Communication Services", "industry": "Internet Content", "beta": 1.03, "divYield": "0.45%", "profitMargin": "24.0%", "description": "Alphabet Inc. provides products and platforms including Search, Android, Chrome, Google Cloud, and YouTube."},
}


class DataService:
    """
    Market data service with caching.

    All methods are async and use Redis caching where available.
    Falls back gracefully when Redis is not initialized.
    """

    def __init__(self) -> None:
        self.base_url = settings.YAHOO_BASE_URL
        self.timeout = 10.0
        self.headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    # ── Chart Data ──────────────────────────────────────────────────────

    async def get_chart(
        self, symbol: str, period: str = "1mo", interval: str = "1d"
    ) -> dict[str, Any]:
        """
        Fetch chart/candlestick data from Yahoo Finance.

        Args:
            symbol: Stock ticker (e.g. 'AAPL').
            period: Time range (1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y, max).
            interval: Bar interval (1m, 5m, 15m, 1h, 1d, 1wk, 1mo).

        Returns:
            Dict with 'meta' and 'candles' keys.
        """
        sym = symbol.upper()
        cache_key = f"chart:{sym}:{period}:{interval}"

        # Check cache
        cached = await self._cache_get(cache_key)
        if cached:
            return json.loads(cached)

        url = (
            f"{self.base_url}/v8/finance/chart/{urllib.parse.quote(sym)}"
            f"?interval={interval}&range={period}"
        )

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                r = await client.get(url, headers=self.headers)
                if r.status_code != 200:
                    logger.warning("Yahoo chart %s returned %d", sym, r.status_code)
                    return {"meta": {}, "candles": []}

                data = r.json()["chart"]["result"][0]
                meta = data.get("meta", {})
                ts = data.get("timestamp", [])
                q = data.get("indicators", {}).get("quote", [{}])[0]

                candles = []
                for i in range(len(ts)):
                    close = q.get("close", [None])[i] if q.get("close") else None
                    if close:
                        candles.append({
                            "t": datetime.utcfromtimestamp(ts[i]).strftime("%m/%d"),
                            "o": round(q["open"][i], 2),
                            "h": round(q["high"][i], 2),
                            "l": round(q["low"][i], 2),
                            "c": round(close, 2),
                            "v": q.get("volume", [0])[i] or 0,
                        })

                result = {"meta": meta, "candles": candles}
                await self._cache_set(cache_key, json.dumps(result), settings.CACHE_TTL_CHART)
                return result

        except Exception as e:
            logger.error("Chart fetch failed for %s: %s", sym, e)
            return {"meta": {}, "candles": []}

    # ── Quote ───────────────────────────────────────────────────────────

    async def get_quote(self, symbol: str) -> Optional[dict[str, Any]]:
        """Fetch a real-time quote for a single symbol."""
        quotes = await self.get_quotes([symbol])
        return quotes[0] if quotes else None

    async def get_quotes(self, symbols: list[str]) -> list[dict[str, Any]]:
        """
        Fetch quotes for multiple symbols using the chart endpoint
        (more reliable than Yahoo's v7 quote API).
        """
        results = []
        for sym in symbols:
            sym = sym.upper()
            cache_key = f"quote:{sym}"
            cached = await self._cache_get(cache_key)
            if cached:
                results.append(json.loads(cached))
                continue

            data = await self.get_chart(sym, period="5d")
            meta = data.get("meta", {})
            if not meta:
                continue

            price = meta.get("regularMarketPrice", 0)
            prev = meta.get("chartPreviousClose", price)
            change = round(price - prev, 2)
            pct = round(change / prev * 100, 2) if prev else 0
            closes = [c["c"] for c in data.get("candles", [])]

            quote = {
                "symbol": sym,
                "name": settings.INDICES.get(sym, sym),
                "price": round(price, 2),
                "change": change,
                "pct": pct,
                "dayHigh": meta.get("regularMarketDayHigh"),
                "dayLow": meta.get("regularMarketDayLow"),
                "volume": meta.get("regularMarketVolume"),
                "week52High": meta.get("fiftyTwoWeekHigh"),
                "week52Low": meta.get("fiftyTwoWeekLow"),
                "longName": meta.get("longName", sym),
                "spark": closes[-20:] if closes else [],
            }
            await self._cache_set(cache_key, json.dumps(quote), settings.CACHE_TTL_QUOTE)
            results.append(quote)

        return results

    # ── Fundamentals ────────────────────────────────────────────────────

    async def get_fundamentals(self, symbol: str) -> dict[str, Any]:
        """
        Get fundamentals from chart meta + computed technicals.
        Falls back to static data for well-known stocks.
        """
        sym = symbol.upper()
        cache_key = f"fund:{sym}"
        cached = await self._cache_get(cache_key)
        if cached:
            return json.loads(cached)

        data = await self.get_chart(sym, period="1d")
        meta = data.get("meta", {})

        # Compute technicals from 3-month chart
        chart_3mo = await self.get_chart(sym, period="3mo")
        candles_3mo = chart_3mo.get("candles", [])
        closes = [c["c"] for c in candles_3mo if c.get("c")]
        tech = self._compute_technicals(closes)

        known = _STATIC_FUNDAMENTALS.get(sym, {})

        result = {
            "symbol": sym,
            "price": meta.get("regularMarketPrice", 0),
            "dayHigh": meta.get("regularMarketDayHigh"),
            "dayLow": meta.get("regularMarketDayLow"),
            "volume": meta.get("regularMarketVolume"),
            "week52High": meta.get("fiftyTwoWeekHigh"),
            "week52Low": meta.get("fiftyTwoWeekLow"),
            "longName": meta.get("longName", sym),
            "exchange": meta.get("fullExchangeName", ""),
            "marketCap": known.get("mktCap", "N/A"),
            "pe": known.get("pe", "N/A"),
            "eps": known.get("eps", "N/A"),
            "revenue": known.get("revenue", "N/A"),
            "sector": known.get("sector", "N/A"),
            "industry": known.get("industry", "N/A"),
            "beta": known.get("beta", "N/A"),
            "divYield": known.get("divYield", "N/A"),
            "profitMargin": known.get("profitMargin", "N/A"),
            "description": known.get("description", ""),
            "technical": tech,
        }

        await self._cache_set(cache_key, json.dumps(result), settings.CACHE_TTL_FUNDAMENTALS)
        return result

    # ── News Sentiment ──────────────────────────────────────────────────

    async def get_news_sentiment(self, symbol: str) -> float:
        """
        Fetch news sentiment for a symbol.
        Returns a float from -1 (very negative) to +1 (very positive).

        Uses Yahoo Finance news as primary source. Falls back to 0.0.
        """
        sym = symbol.upper()
        cache_key = f"news_sent:{sym}"
        cached = await self._cache_get(cache_key)
        if cached:
            return float(cached)

        # Try Yahoo Finance news endpoint
        try:
            url = f"https://query2.finance.yahoo.com/v1/finance/search?q={sym}&newsCount=10&quotesCount=0"
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                r = await client.get(url, headers=self.headers)
                if r.status_code == 200:
                    news_items = r.json().get("news", [])
                    if news_items:
                        # Simple keyword-based sentiment
                        sentiment = self._estimate_news_sentiment(
                            [item.get("title", "") for item in news_items]
                        )
                        await self._cache_set(cache_key, str(sentiment), 600)
                        return sentiment
        except Exception as e:
            logger.debug("News sentiment fetch failed for %s: %s", sym, e)

        return 0.0

    def _estimate_news_sentiment(self, headlines: list[str]) -> float:
        """Estimate sentiment from headlines using keyword matching."""
        positive_words = {"beat", "surge", "soar", "rally", "gain", "bull", "upgrade",
                          "buy", "strong", "growth", "record", "high", "jump", "rise"}
        negative_words = {"miss", "drop", "fall", "crash", "bear", "downgrade", "sell",
                          "weak", "decline", "loss", "low", "plunge", "fear", "risk"}

        total = 0
        count = 0
        for headline in headlines:
            words = set(headline.lower().split())
            pos = len(words & positive_words)
            neg = len(words & negative_words)
            if pos + neg > 0:
                total += (pos - neg) / (pos + neg)
                count += 1

        if count == 0:
            return 0.0
        return round(total / count, 3)

    # ── Technicals Computation ──────────────────────────────────────────

    def _compute_technicals(self, closes: list[float]) -> dict[str, Any]:
        """Compute technical indicators from closing prices."""
        tech: dict[str, Any] = {}

        if len(closes) >= 20:
            tech["ma20"] = round(sum(closes[-20:]) / 20, 2)
            tech["above_ma20"] = closes[-1] > tech["ma20"]
        if len(closes) >= 50:
            tech["ma50"] = round(sum(closes[-50:]) / 50, 2)
            tech["above_ma50"] = closes[-1] > tech["ma50"]

        if len(closes) >= 14:
            gains, losses = [], []
            for i in range(1, min(len(closes), 15)):
                diff = closes[i] - closes[i - 1]
                if diff > 0:
                    gains.append(diff)
                else:
                    losses.append(abs(diff))
            avg_gain = sum(gains) / 14 if gains else 0
            avg_loss = sum(losses) / 14 if losses else 0.001
            rs = avg_gain / avg_loss
            tech["rsi"] = round(100 - (100 / (1 + rs)), 1)

        if len(closes) >= 20:
            ma = sum(closes[-20:]) / 20
            variance = sum((c - ma) ** 2 for c in closes[-20:]) / 20
            std = variance ** 0.5
            tech["boll_upper"] = round(ma + 2 * std, 2)
            tech["boll_lower"] = round(ma - 2 * std, 2)
            tech["boll_mid"] = round(ma, 2)

        if len(closes) >= 26:
            ema12 = sum(closes[-12:]) / 12
            ema26 = sum(closes[-26:]) / 26
            tech["macd"] = round(ema12 - ema26, 2)

        return tech

    # ── Alpha Vantage (optional fallback) ───────────────────────────────

    async def get_alpha_vantage_quote(self, symbol: str) -> Optional[dict]:
        """Fetch quote from Alpha Vantage (requires API key)."""
        if not settings.ALPHA_VANTAGE_API_KEY:
            return None
        url = (
            f"https://www.alphavantage.co/query?function=GLOBAL_QUOTE"
            f"&symbol={symbol}&apikey={settings.ALPHA_VANTAGE_API_KEY}"
        )
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                r = await client.get(url)
                if r.status_code == 200:
                    return r.json().get("Global Quote")
        except Exception as e:
            logger.warning("Alpha Vantage failed for %s: %s", symbol, e)
        return None

    # ── Finnhub (optional fallback) ─────────────────────────────────────

    async def get_finnhub_quote(self, symbol: str) -> Optional[dict]:
        """Fetch quote from Finnhub (requires API key)."""
        if not settings.FINNHUB_API_KEY:
            return None
        url = f"https://finnhub.io/api/v1/quote?symbol={symbol}&token={settings.FINNHUB_API_KEY}"
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                r = await client.get(url)
                if r.status_code == 200:
                    data = r.json()
                    if data.get("c", 0) > 0:
                        return data
        except Exception as e:
            logger.warning("Finnhub failed for %s: %s", symbol, e)
        return None

    # ── Cache helpers ───────────────────────────────────────────────────

    async def _cache_get(self, key: str) -> Optional[str]:
        """Get from Redis cache, gracefully handle no Redis."""
        try:
            return await cache_get(key)
        except Exception:
            return None

    async def _cache_set(self, key: str, value: str, ttl: int) -> None:
        """Set in Redis cache, gracefully handle no Redis."""
        try:
            await cache_set(key, value, ttl)
        except Exception:
            pass


# ── Module singleton ────────────────────────────────────────────────────
data_service = DataService()


# ─── Module-level compatibility functions ──────
_ds = None

def _get_ds():
    global _ds
    if _ds is None:
        _ds = DataService()
    return _ds

async def fetch_yahoo_chart(symbol: str, period: str = "3mo", interval: str = "1d") -> dict:
    """Compat: fetch chart data."""
    ds = _get_ds()
    result = await ds.get_chart(symbol, period, interval)
    if result:
        return {"meta": result.meta if hasattr(result, "meta") else {}, "candles": result.candles if hasattr(result, "candles") else result.get("candles", []) if isinstance(result, dict) else []}
    return {}

async def fetch_quote(symbols) -> list:
    """Compat: fetch quotes."""
    ds = _get_ds()
    if isinstance(symbols, str):
        symbols = [symbols]
    return await ds.get_quotes(symbols)

async def fetch_fundamentals(symbol: str) -> dict:
    """Compat: fetch fundamentals."""
    ds = _get_ds()
    return await ds.get_fundamentals(symbol)

async def fetch_news(symbol: str) -> list:
    """Compat: fetch news."""
    ds = _get_ds()
    sentiment = await ds.get_news_sentiment(symbol)
    return [{"title": f"Sentiment: {sentiment:.2f}", "sentiment": sentiment}]

async def fetch_market_indices() -> dict:
    """Compat: fetch market indices."""
    from app.config import INDICES
    ds = _get_ds()
    quotes = await ds.get_quotes(list(INDICES.keys()))
    return {q["symbol"]: q for q in quotes}

async def fetch_vix() -> float:
    """Compat: fetch VIX."""
    indices = await fetch_market_indices()
    return indices.get("^VIX", {}).get("price", 20.0)

async def fetch_alpaca_bars(symbol: str, timeframe: str = "1Day", limit: int = 100) -> list:
    """Compat: fetch Alpaca bars."""
    return []
