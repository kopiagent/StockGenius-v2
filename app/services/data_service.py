"""
Data Service — External market data fetching.

Primary source for quotes/charts: Alpaca Markets (real-time IEX feed).
Fallback for quotes/charts: yfinance + Yahoo Finance HTTP API.
Fundamentals/Options/Institutional/News: yfinance only (Alpaca doesn't provide).

All US stocks supported via Alpaca — no hardcoded ticker limits.
"""
from __future__ import annotations

import json
import logging
import urllib.parse
from datetime import datetime, timezone, timedelta
from typing import Any, Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

# ── Try importing yfinance ──────────────────────────────────────────────
try:
    import yfinance as yf
    _HAS_YFINANCE = True
except ImportError:
    _HAS_YFINANCE = False
    logger.warning("yfinance not installed — will use HTTP fallback for data fetching")

# ── Alpaca config ──────────────────────────────────────────────────────
ALPACA_DATA_BASE = "https://data.alpaca.markets"
ALPACA_TRADE_BASE = "https://paper-api.alpaca.markets"  # paper for data; key works on both

def _alpaca_headers() -> dict:
    return {
        "APCA-API-KEY-ID": settings.ALPACA_KEY_ID,
        "APCA-API-SECRET-KEY": settings.ALPACA_SECRET,
    }

def _has_alpaca() -> bool:
    return bool(settings.ALPACA_KEY_ID and settings.ALPACA_SECRET)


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


def _format_mktcap(val: Any) -> str:
    """Format market cap number to human-readable string."""
    if val is None:
        return "N/A"
    try:
        n = float(val)
        if n >= 1e12:
            return f"${n / 1e12:.2f}T"
        if n >= 1e9:
            return f"${n / 1e9:.2f}B"
        if n >= 1e6:
            return f"${n / 1e6:.2f}M"
        return f"${n:,.0f}"
    except (TypeError, ValueError):
        return str(val)


def _format_pct(val: Any) -> str:
    """Format a ratio as a percentage string."""
    if val is None:
        return "N/A"
    try:
        return f"{float(val) * 100:.1f}%"
    except (TypeError, ValueError):
        return str(val)


# ── Alpaca timeframe mapping ───────────────────────────────────────────
_ALPACA_TIMEFRAME_MAP = {
    "1m": "1Min", "5m": "5Min", "15m": "15Min", "1h": "1Hour", "1d": "1Day",
    "1wk": "1Week", "1mo": "1Month",
}

def _alpaca_timeframe(interval: str) -> str:
    return _ALPACA_TIMEFRAME_MAP.get(interval, "1Day")

def _alpaca_period_to_dates(period: str) -> tuple[str, str]:
    """Convert a yfinance-style period to Alpaca start/end dates."""
    now = datetime.now(timezone.utc)
    period_map = {
        "1d": 1, "5d": 5, "1mo": 30, "3mo": 90, "6mo": 180,
        "1y": 365, "2y": 730, "5y": 1825, "10y": 3650,
    }
    days = period_map.get(period, 30)
    start = (now - timedelta(days=days)).strftime("%Y-%m-%d")
    end = now.strftime("%Y-%m-%d")
    return start, end


class DataService:
    """
    Market data service with caching.

    Data source priority:
    - Quotes/Charts: Alpaca → yfinance → Yahoo HTTP
    - Fundamentals/Options/Institutional/News: yfinance → static fallback
    - Macro: yfinance → defaults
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
        Fetch chart/candlestick data.

        Priority: Alpaca → yfinance → Yahoo HTTP API.
        """
        sym = symbol.upper()
        cache_key = f"chart:{sym}:{period}:{interval}"

        cached = await self._cache_get(cache_key)
        if cached:
            return json.loads(cached)

        # 1) Try Alpaca (primary for bars)
        if _has_alpaca():
            try:
                result = await self._fetch_chart_alpaca(sym, period, interval)
                if result and result.get("candles"):
                    await self._cache_set(cache_key, json.dumps(result), settings.CACHE_TTL_CHART)
                    return result
            except Exception as e:
                logger.warning("Alpaca chart failed for %s, falling back: %s", sym, e)

        # 2) Try yfinance
        if _HAS_YFINANCE:
            try:
                result = await self._fetch_chart_yfinance(sym, period, interval)
                if result and result.get("candles"):
                    await self._cache_set(cache_key, json.dumps(result), settings.CACHE_TTL_CHART)
                    return result
            except Exception as e:
                logger.warning("yfinance chart failed for %s, falling back to HTTP: %s", sym, e)

        # 3) Yahoo HTTP fallback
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

    async def _fetch_chart_alpaca(self, sym: str, period: str, interval: str) -> dict:
        """Fetch historical bars from Alpaca Markets (IEX feed)."""
        tf = _alpaca_timeframe(interval)
        start, end = _alpaca_period_to_dates(period)

        url = f"{ALPACA_DATA_BASE}/v2/stocks/{sym}/bars"
        params = {
            "timeframe": tf,
            "start": start,
            "end": end,
            "limit": 10000,
            "feed": "iex",  # Free IEX feed
            "sort": "asc",
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            r = await client.get(url, headers=_alpaca_headers(), params=params)
            if r.status_code != 200:
                logger.warning("Alpaca bars %s returned %d: %s", sym, r.status_code, r.text[:200])
                return {"meta": {}, "candles": []}

            data = r.json()
            bars = data.get("bars", [])

            if not bars:
                return {"meta": {}, "candles": []}

            candles = []
            for bar in bars:
                dt = datetime.fromisoformat(bar["t"].replace("Z", "+00:00"))
                candles.append({
                    "t": dt.strftime("%m/%d"),
                    "o": round(bar["o"], 2),
                    "h": round(bar["h"], 2),
                    "l": round(bar["l"], 2),
                    "c": round(bar["c"], 2),
                    "v": int(bar["v"]),
                })

            # Build meta from last bar + snapshot
            last_close = candles[-1]["c"] if candles else 0
            meta = {"regularMarketPrice": last_close, "longName": sym}

            # Enrich with snapshot if available
            try:
                snapshot = await self._fetch_alpaca_snapshot(sym)
                if snapshot:
                    meta["regularMarketPrice"] = snapshot.get("price", last_close)
                    meta["regularMarketDayHigh"] = snapshot.get("day_high")
                    meta["regularMarketDayLow"] = snapshot.get("day_low")
                    meta["regularMarketVolume"] = snapshot.get("volume")
                    meta["fiftyTwoWeekHigh"] = snapshot.get("week52_high")
                    meta["fiftyTwoWeekLow"] = snapshot.get("week52_low")
                    meta["chartPreviousClose"] = snapshot.get("prev_close")
            except Exception:
                pass

            return {"meta": meta, "candles": candles}

    async def _fetch_alpaca_snapshot(self, sym: str) -> Optional[dict]:
        """Fetch a single stock snapshot from Alpaca."""
        url = f"{ALPACA_DATA_BASE}/v2/stocks/{sym}/snapshot"
        params = {"feed": "iex"}

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            r = await client.get(url, headers=_alpaca_headers(), params=params)
            if r.status_code != 200:
                return None

            data = r.json()
            latest_trade = data.get("latestTrade", {})
            daily_bar = data.get("dailyBar", {})
            prev_bar = data.get("prevDailyBar", {})

            price = latest_trade.get("p", daily_bar.get("c", 0))
            prev_close = prev_bar.get("c", price)

            return {
                "price": round(price, 2),
                "day_high": round(daily_bar.get("h", 0), 2),
                "day_low": round(daily_bar.get("l", 0), 2),
                "volume": int(daily_bar.get("v", 0)),
                "prev_close": round(prev_close, 2),
                "change": round(price - prev_close, 2) if prev_close else 0,
                "pct": round((price - prev_close) / prev_close * 100, 2) if prev_close else 0,
            }

    async def _fetch_chart_yfinance(self, sym: str, period: str, interval: str) -> dict:
        """Fetch chart data using yfinance library."""
        import asyncio

        def _do_fetch():
            ticker = yf.Ticker(sym)
            df = ticker.history(period=period, interval=interval)
            if df.empty:
                return {"meta": {}, "candles": []}

            candles = []
            for idx, row in df.iterrows():
                candles.append({
                    "t": idx.strftime("%m/%d"),
                    "o": round(float(row["Open"]), 2),
                    "h": round(float(row["High"]), 2),
                    "l": round(float(row["Low"]), 2),
                    "c": round(float(row["Close"]), 2),
                    "v": int(row.get("Volume", 0)),
                })

            meta = {}
            try:
                fi = ticker.fast_info
                meta["regularMarketPrice"] = float(fi.get("lastPrice", df.iloc[-1]["Close"]))
                meta["regularMarketDayHigh"] = float(fi.get("dayHigh", df.iloc[-1]["High"]))
                meta["regularMarketDayLow"] = float(fi.get("dayLow", df.iloc[-1]["Low"]))
                meta["regularMarketVolume"] = int(fi.get("lastVolume", df.iloc[-1].get("Volume", 0)))
                meta["fiftyTwoWeekHigh"] = float(fi.get("yearHigh", 0))
                meta["fiftyTwoWeekLow"] = float(fi.get("yearLow", 0))
                meta["longName"] = sym
            except Exception:
                if candles:
                    last = candles[-1]
                    meta["regularMarketPrice"] = last["c"]
                    meta["longName"] = sym

            return {"meta": meta, "candles": candles}

        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _do_fetch)

    # ── Quote ───────────────────────────────────────────────────────────

    async def get_quote(self, symbol: str) -> Optional[dict[str, Any]]:
        """Fetch a real-time quote for a single symbol."""
        quotes = await self.get_quotes([symbol])
        return quotes[0] if quotes else None

    async def get_quotes(self, symbols: list[str]) -> list[dict[str, Any]]:
        """
        Fetch quotes for multiple symbols.

        Priority: Alpaca snapshots (batch, fast) → yfinance → chart-based.
        """
        results = []
        to_fetch = []

        # Check cache first
        for sym in symbols:
            sym = sym.upper()
            cache_key = f"quote:{sym}"
            cached = await self._cache_get(cache_key)
            if cached:
                results.append(json.loads(cached))
            else:
                to_fetch.append(sym)

        if not to_fetch:
            return results

        # 1) Try Alpaca batch snapshots (fastest)
        if _has_alpaca() and to_fetch:
            try:
                alpaca_quotes = await self._fetch_quotes_alpaca(to_fetch)
                for q in alpaca_quotes:
                    cache_key = f"quote:{q['symbol']}"
                    await self._cache_set(cache_key, json.dumps(q), settings.CACHE_TTL_QUOTE)
                    results.append(q)
                    to_fetch = [s for s in to_fetch if s != q["symbol"]]
            except Exception as e:
                logger.warning("Alpaca batch quotes failed: %s", e)

        # 2) Remaining: try yfinance
        for sym in to_fetch[:]:
            quote = None
            if _HAS_YFINANCE:
                try:
                    quote = await self._fetch_quote_yfinance(sym)
                except Exception as e:
                    logger.warning("yfinance quote failed for %s: %s", sym, e)

            # 3) Fallback: chart-based quote
            if quote is None:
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

            if quote:
                cache_key = f"quote:{sym}"
                await self._cache_set(cache_key, json.dumps(quote), settings.CACHE_TTL_QUOTE)
                results.append(quote)

        return results

    async def _fetch_quotes_alpaca(self, symbols: list[str]) -> list[dict]:
        """Batch fetch snapshots from Alpaca (IEX feed). Up to 1000 symbols."""
        # Alpaca snapshots endpoint supports comma-separated symbols
        sym_str = ",".join(symbols)
        url = f"{ALPACA_DATA_BASE}/v2/stocks/snapshots"
        params = {"symbols": sym_str, "feed": "iex"}

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            r = await client.get(url, headers=_alpaca_headers(), params=params)
            if r.status_code != 200:
                logger.warning("Alpaca snapshots returned %d: %s", r.status_code, r.text[:200])
                return []

            data = r.json()
            results = []

            for sym, snap in data.items():
                latest_trade = snap.get("latestTrade", {})
                daily_bar = snap.get("dailyBar", {})
                prev_bar = snap.get("prevDailyBar", {})

                price = latest_trade.get("p", daily_bar.get("c", 0))
                prev_close = prev_bar.get("c", price)
                change = round(price - prev_close, 2) if prev_close else 0
                pct = round(change / prev_close * 100, 2) if prev_close else 0

                results.append({
                    "symbol": sym,
                    "name": settings.INDICES.get(sym, sym),
                    "price": round(price, 2),
                    "change": change,
                    "pct": pct,
                    "dayHigh": round(daily_bar.get("h", 0), 2),
                    "dayLow": round(daily_bar.get("l", 0), 2),
                    "volume": int(daily_bar.get("v", 0)),
                    "week52High": None,
                    "week52Low": None,
                    "longName": sym,
                    "spark": [],
                })

            return results

    async def _fetch_quote_yfinance(self, sym: str) -> Optional[dict]:
        """Fetch a quote using yfinance."""
        import asyncio

        def _do_fetch():
            ticker = yf.Ticker(sym)
            info = ticker.fast_info
            price = float(info.get("lastPrice", 0))
            if price <= 0:
                return None

            prev = float(info.get("previousClose", price))
            change = round(price - prev, 2)
            pct = round(change / prev * 100, 2) if prev else 0

            return {
                "symbol": sym,
                "name": settings.INDICES.get(sym, sym),
                "price": round(price, 2),
                "change": change,
                "pct": pct,
                "dayHigh": float(info.get("dayHigh", 0)),
                "dayLow": float(info.get("dayLow", 0)),
                "volume": int(info.get("lastVolume", 0)),
                "week52High": float(info.get("yearHigh", 0)),
                "week52Low": float(info.get("yearLow", 0)),
                "longName": sym,
                "spark": [],
            }

        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _do_fetch)

    # ── Fundamentals ────────────────────────────────────────────────────

    async def get_fundamentals(self, symbol: str) -> dict[str, Any]:
        """
        Get fundamentals — yfinance only (Alpaca doesn't provide).
        Falls back to static data for well-known stocks.
        """
        sym = symbol.upper()
        cache_key = f"fund:{sym}"
        cached = await self._cache_get(cache_key)
        if cached:
            return json.loads(cached)

        # Compute technicals from 3-month chart
        chart_3mo = await self.get_chart(sym, period="3mo")
        candles_3mo = chart_3mo.get("candles", [])
        closes = [c["c"] for c in candles_3mo if c.get("c")]
        tech = self._compute_technicals(closes)

        # Try yfinance for real fundamentals
        yf_data = {}
        if _HAS_YFINANCE:
            try:
                yf_data = await self._fetch_fundamentals_yfinance(sym)
            except Exception as e:
                logger.warning("yfinance fundamentals failed for %s: %s", sym, e)

        # Get chart meta for price data
        chart = await self.get_chart(sym, period="1d")
        meta = chart.get("meta", {})

        static = _STATIC_FUNDAMENTALS.get(sym, {})

        result = {
            "symbol": sym,
            "price": meta.get("regularMarketPrice", yf_data.get("price", 0)),
            "dayHigh": meta.get("regularMarketDayHigh", yf_data.get("dayHigh")),
            "dayLow": meta.get("regularMarketDayLow", yf_data.get("dayLow")),
            "volume": meta.get("regularMarketVolume", yf_data.get("volume")),
            "week52High": meta.get("fiftyTwoWeekHigh", yf_data.get("week52High")),
            "week52Low": meta.get("fiftyTwoWeekLow", yf_data.get("week52Low")),
            "longName": meta.get("longName", yf_data.get("longName", sym)),
            "exchange": meta.get("fullExchangeName", yf_data.get("exchange", "")),
            "marketCap": yf_data.get("marketCap", static.get("mktCap", "N/A")),
            "pe": yf_data.get("pe", static.get("pe", "N/A")),
            "eps": yf_data.get("eps", static.get("eps", "N/A")),
            "revenue": yf_data.get("revenue", static.get("revenue", "N/A")),
            "sector": yf_data.get("sector", static.get("sector", "N/A")),
            "industry": yf_data.get("industry", static.get("industry", "N/A")),
            "beta": yf_data.get("beta", static.get("beta", "N/A")),
            "divYield": yf_data.get("divYield", static.get("divYield", "N/A")),
            "profitMargin": yf_data.get("profitMargin", static.get("profitMargin", "N/A")),
            "description": yf_data.get("description", static.get("description", "")),
            "technical": tech,
        }

        await self._cache_set(cache_key, json.dumps(result), settings.CACHE_TTL_FUNDAMENTALS)
        return result

    async def _fetch_fundamentals_yfinance(self, sym: str) -> dict:
        """Fetch fundamental data using yfinance .info property."""
        import asyncio

        def _do_fetch():
            ticker = yf.Ticker(sym)
            info = ticker.info
            if not info or info.get("trailingPegRatio") is None and not info.get("sector"):
                return {}

            return {
                "marketCap": _format_mktcap(info.get("marketCap")),
                "pe": info.get("trailingPE") or info.get("forwardPE") or "N/A",
                "eps": info.get("trailingEps") or info.get("forwardEps") or "N/A",
                "revenue": _format_mktcap(info.get("totalRevenue")),
                "sector": info.get("sector", "N/A"),
                "industry": info.get("industry", "N/A"),
                "beta": info.get("beta", "N/A"),
                "divYield": _format_pct(info.get("dividendYield")),
                "profitMargin": _format_pct(info.get("profitMargins")),
                "description": info.get("longBusinessSummary", ""),
                "longName": info.get("longName", sym),
                "exchange": info.get("exchange", ""),
                "week52High": info.get("fiftyTwoWeekHigh"),
                "week52Low": info.get("fiftyTwoWeekLow"),
                "price": info.get("currentPrice") or info.get("regularMarketPrice"),
            }

        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _do_fetch)

    # ── News Sentiment ──────────────────────────────────────────────────

    async def get_news_sentiment(self, symbol: str) -> float:
        """
        Fetch news sentiment for a symbol.
        Returns a float from -1 (very negative) to +1 (very positive).
        """
        sym = symbol.upper()
        cache_key = f"news_sent:{sym}"
        cached = await self._cache_get(cache_key)
        if cached:
            return float(cached)

        headlines: list[str] = []

        if _HAS_YFINANCE:
            try:
                yf_headlines = await self._fetch_yfinance_news(sym)
                if yf_headlines:
                    headlines = yf_headlines
            except Exception as e:
                logger.debug("yfinance news failed for %s: %s", sym, e)

        if not headlines:
            try:
                url = f"https://query2.finance.yahoo.com/v1/finance/search?q={sym}&newsCount=10&quotesCount=0"
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    r = await client.get(url, headers=self.headers)
                    if r.status_code == 200:
                        news_items = r.json().get("news", [])
                        headlines = [item.get("title", "") for item in news_items]
            except Exception as e:
                logger.debug("Yahoo news search failed for %s: %s", sym, e)

        if headlines:
            sentiment = self._estimate_news_sentiment(headlines)
            await self._cache_set(cache_key, str(sentiment), 600)
            return sentiment

        return 0.0

    async def _fetch_yfinance_news(self, sym: str) -> list[str]:
        """Fetch news headlines using yfinance."""
        import asyncio

        def _do_fetch():
            ticker = yf.Ticker(sym)
            news = ticker.news
            if not news:
                return []
            return [item.get("title", "") for item in news if item.get("title")]

        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _do_fetch)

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

    # ── Macro Data ──────────────────────────────────────────────────────

    async def get_macro_data(self) -> dict[str, Any]:
        """
        Fetch macro-economic indicators (VIX, 10Y Treasury yield, etc.)
        Uses yfinance for VIX/TNX indices.
        """
        cache_key = "macro:indicators"
        cached = await self._cache_get(cache_key)
        if cached:
            return json.loads(cached)

        result = {"vix": 20.0, "tnx_10y": 4.0, "breadth": 0.5}

        if _HAS_YFINANCE:
            try:
                macro = await self._fetch_macro_yfinance()
                result.update(macro)
            except Exception as e:
                logger.warning("yfinance macro data fetch failed: %s", e)

        await self._cache_set(cache_key, json.dumps(result), 300)
        return result

    async def _fetch_macro_yfinance(self) -> dict:
        """Fetch VIX and 10Y yield using yfinance."""
        import asyncio

        def _do_fetch():
            data = {}
            try:
                vix = yf.Ticker("^VIX")
                vix_price = vix.fast_info.get("lastPrice")
                if vix_price:
                    data["vix"] = round(float(vix_price), 2)
            except Exception as e:
                logger.debug("VIX fetch failed: %s", e)

            try:
                tnx = yf.Ticker("^TNX")
                tnx_price = tnx.fast_info.get("lastPrice")
                if tnx_price:
                    data["tnx_10y"] = round(float(tnx_price), 2)
            except Exception as e:
                logger.debug("TNX fetch failed: %s", e)

            return data

        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _do_fetch)

    # ── Options Data ────────────────────────────────────────────────────

    async def get_options_data(self, symbol: str) -> dict[str, Any]:
        """
        Fetch options chain data. yfinance only (Alpaca has no options API).
        """
        sym = symbol.upper()
        cache_key = f"options:{sym}"
        cached = await self._cache_get(cache_key)
        if cached:
            return json.loads(cached)

        result = {
            "put_call_ratio": 1.0,
            "implied_volatility": 0.0,
            "options_volume": 0,
            "has_chain": False,
        }

        if _HAS_YFINANCE:
            try:
                options = await self._fetch_options_yfinance(sym)
                result.update(options)
            except Exception as e:
                logger.debug("yfinance options failed for %s: %s", sym, e)

        await self._cache_set(cache_key, json.dumps(result), 600)
        return result

    async def _fetch_options_yfinance(self, sym: str) -> dict:
        """Fetch options data using yfinance."""
        import asyncio

        def _do_fetch():
            ticker = yf.Ticker(sym)
            expirations = ticker.options
            if not expirations:
                return {"has_chain": False}

            chain = ticker.option_chain(expirations[0])
            calls = chain.calls
            puts = chain.puts

            call_vol = calls["volume"].sum() if not calls.empty else 0
            put_vol = puts["volume"].sum() if not puts.empty else 0
            total_vol = call_vol + put_vol
            pc_ratio = round(put_vol / call_vol, 2) if call_vol > 0 else 1.0

            avg_iv = 0.0
            if not calls.empty and "impliedVolatility" in calls.columns:
                avg_iv = round(float(calls["impliedVolatility"].mean()), 4)

            return {
                "put_call_ratio": pc_ratio,
                "implied_volatility": avg_iv,
                "options_volume": int(total_vol),
                "has_chain": True,
            }

        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _do_fetch)

    # ── Institutional Data ──────────────────────────────────────────────

    async def get_institutional_data(self, symbol: str) -> dict[str, Any]:
        """
        Fetch institutional ownership data. yfinance only.
        """
        sym = symbol.upper()
        cache_key = f"inst:{sym}"
        cached = await self._cache_get(cache_key)
        if cached:
            return json.loads(cached)

        result = {
            "institutional_ownership": "N/A",
            "shares_outstanding": "N/A",
            "float_shares": "N/A",
            "insider_ownership": "N/A",
        }

        if _HAS_YFINANCE:
            try:
                inst = await self._fetch_institutional_yfinance(sym)
                result.update(inst)
            except Exception as e:
                logger.debug("yfinance institutional failed for %s: %s", sym, e)

        await self._cache_set(cache_key, json.dumps(result), 3600)
        return result

    async def _fetch_institutional_yfinance(self, sym: str) -> dict:
        """Fetch institutional data using yfinance."""
        import asyncio

        def _do_fetch():
            ticker = yf.Ticker(sym)
            info = ticker.info
            if not info:
                return {}

            result = {}

            inst_pct = info.get("heldPercentInstitutions")
            if inst_pct is not None:
                result["institutional_ownership"] = f"{float(inst_pct) * 100:.1f}%"

            shares = info.get("sharesOutstanding")
            if shares:
                result["shares_outstanding"] = _format_mktcap(shares).replace("$", "") + " shares"

            float_s = info.get("floatShares")
            if float_s:
                result["float_shares"] = _format_mktcap(float_s).replace("$", "") + " shares"

            insider_pct = info.get("heldPercentInsiders")
            if insider_pct is not None:
                result["insider_ownership"] = f"{float(insider_pct) * 100:.1f}%"

            return result

        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, _do_fetch)

    # ── Alpaca Asset Validation ─────────────────────────────────────────

    async def validate_alpaca_asset(self, symbol: str) -> Optional[dict]:
        """Check if a symbol is tradable on Alpaca. Returns asset info or None."""
        if not _has_alpaca():
            return None

        url = f"{ALPACA_TRADE_BASE}/v2/assets/{symbol.upper()}"
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                r = await client.get(url, headers=_alpaca_headers())
                if r.status_code == 200:
                    return r.json()
        except Exception as e:
            logger.debug("Alpaca asset check failed for %s: %s", symbol, e)
        return None

    async def search_alpaca_assets(self, keyword: str, limit: int = 20) -> list[dict]:
        """Search Alpaca assets by keyword."""
        if not _has_alpaca():
            return []

        url = f"{ALPACA_TRADE_BASE}/v2/assets"
        params = {"status": "active", "asset_class": "us_equity"}
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                r = await client.get(url, headers=_alpaca_headers(), params=params)
                if r.status_code != 200:
                    return []

                assets = r.json()
                keyword_lower = keyword.lower()
                matches = [
                    {"symbol": a["symbol"], "name": a.get("name", ""), "exchange": a.get("exchange", "")}
                    for a in assets
                    if keyword_lower in a.get("name", "").lower() or keyword_lower in a.get("symbol", "").lower()
                ]
                return matches[:limit]
        except Exception as e:
            logger.debug("Alpaca asset search failed: %s", e)
        return []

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
        if not settings.FINNHUB_KEY:
            return None
        url = f"https://finnhub.io/api/v1/quote?symbol={symbol}&token={settings.FINNHUB_KEY}"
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
        try:
            return await cache_get(key)
        except Exception:
            return None

    async def _cache_set(self, key: str, value: str, ttl: int) -> None:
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
    ds = _get_ds()
    macro = await ds.get_macro_data()
    return macro.get("vix", 20.0)

async def fetch_alpaca_bars(symbol: str, timeframe: str = "1Day", limit: int = 100) -> list:
    """Compat: fetch Alpaca bars directly."""
    ds = _get_ds()
    chart = await ds.get_chart(symbol, period="3mo", interval="1d")
    return chart.get("candles", [])
