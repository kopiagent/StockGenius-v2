"""
StockGenius — REST API Routers
Versioned under /api/v1/
"""
import json
import uuid
import logging
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Query, HTTPException, Header
from pydantic import BaseModel
from ..config import DEFAULT_WATCHLIST
from ..database import get_db, get_db_cursor, cache_get, cache_set
from ..services.data_service import (
    fetch_quote, fetch_fundamentals, fetch_yahoo_chart,
    fetch_market_indices, fetch_news, fetch_vix
)
from ..scoring.engine import compute_composite
from ..agents.pipeline import run_full_analysis

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")


# ═══════════════════════════════════════════════════════
# SYSTEM
# ═══════════════════════════════════════════════════════
@router.get("/health")
async def health():
    return {"status": "ok", "version": "2.0.0", "timestamp": datetime.now(timezone.utc).isoformat()}


# ═══════════════════════════════════════════════════════
# MARKET DATA
# ═══════════════════════════════════════════════════════
@router.get("/market/overview")
async def market_overview():
    """Indices + default watchlist."""
    cache_key = "sg:market_overview"
    cached = cache_get(cache_key)
    if cached:
        return cached
    indices = await fetch_market_indices()
    stocks = await fetch_quote(DEFAULT_WATCHLIST)
    vix = indices.get("^VIX", {}).get("price", 20)
    result = {
        "indices": indices,
        "watchlist": stocks,
        "vix": vix,
        "sentiment": "GREED" if vix < 18 else "FEAR" if vix > 30 else "NEUTRAL",
        "updated": datetime.now(timezone.utc).isoformat(),
    }
    cache_set(cache_key, result, ttl=120)
    return result


@router.get("/market/quote/{symbol}")
async def get_quote(symbol: str):
    data = await fetch_quote([symbol.upper()])
    if not data:
        raise HTTPException(404, "Symbol not found")
    return data[0]


@router.get("/market/fundamentals/{symbol}")
async def get_fundamentals(symbol: str):
    return await fetch_fundamentals(symbol.upper())


@router.get("/market/chart/{symbol}")
async def get_chart(symbol: str, period: str = "3mo", interval: str = "1d"):
    data = await fetch_yahoo_chart(symbol.upper(), period, interval)
    return {"candles": data.get("candles", []), "meta": data.get("meta", {})}


@router.get("/market/news/{symbol}")
async def get_news(symbol: str):
    return await fetch_news(symbol.upper())


# ═══════════════════════════════════════════════════════
# ANALYSIS — Core scoring + multi-agent
# ═══════════════════════════════════════════════════════
@router.get("/analysis/{symbol}")
@router.post("/analysis/{symbol}")
async def full_analysis(
    symbol: str,
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
):
    """Full multi-agent analysis with deterministic scoring."""
    sym = symbol.upper()

    # Check cache (5 min)
    cache_key = f"sg:analysis:{sym}"
    cached = cache_get(cache_key)
    if cached:
        return cached

    # Gather data in parallel
    import asyncio
    fund_task = fetch_fundamentals(sym)
    chart_task = fetch_yahoo_chart(sym, "3mo")
    news_task = fetch_news(sym)
    vix_task = fetch_vix()

    fund, chart_data, news, vix = await asyncio.gather(
        fund_task, chart_task, news_task, vix_task
    )

    candles = chart_data.get("candles", [])
    if not fund or not candles:
        raise HTTPException(424, f"Cannot fetch sufficient data for {sym}")

    market_data = {"vix": vix, "breadth": 0.5}

    # Compute deterministic scores
    scores = compute_composite(sym, candles, fund, news, market_data)

    # Run multi-agent pipeline
    report = await run_full_analysis(sym, candles, fund, news, market_data, scores)

    # Save to database
    report_id = str(uuid.uuid4()).replace("-", "")[:20]
    try:
        conn, cur = get_db_cursor()
        cur.execute(
            """INSERT INTO sg_reports (id, symbol, verdict, confidence, composite_score, scores_json, agents_json, summary)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (report_id, sym, scores.verdict, int(scores.composite),
             float(scores.composite), json.dumps(scores.to_dict()),
             json.dumps(report.get("agents", {}), default=str),
             report.get("agents", {}).get("judge", {}).get("executive_summary", ""))
        )
        conn.commit()
        conn.close()
    except Exception as e:
        logger.error(f"DB save error: {e}")

    cache_set(cache_key, report, ttl=300)
    return report


@router.get("/analysis/{symbol}/scores")
async def get_scores_only(symbol: str):
    """Quick scoring without LLM agents — fast path."""
    sym = symbol.upper()
    fund = await fetch_fundamentals(sym)
    chart_data = await fetch_yahoo_chart(sym, "3mo")
    candles = chart_data.get("candles", [])
    vix = await fetch_vix()

    if not fund or not candles:
        raise HTTPException(424, f"Cannot fetch data for {sym}")

    scores = compute_composite(sym, candles, fund, market_data={"vix": vix})
    return scores.to_dict()


# ═══════════════════════════════════════════════════════
# REPORTS — Persistent history
# ═══════════════════════════════════════════════════════
@router.get("/reports")
async def list_reports(symbol: Optional[str] = None, limit: int = 20):
    """List past analysis reports."""
    conn, cur = get_db_cursor()
    if symbol:
        cur.execute(
            "SELECT id, symbol, verdict, composite_score, created_at FROM sg_reports WHERE symbol = %s ORDER BY created_at DESC LIMIT %s",
            (symbol.upper(), limit)
        )
    else:
        cur.execute(
            "SELECT id, symbol, verdict, composite_score, created_at FROM sg_reports ORDER BY created_at DESC LIMIT %s",
            (limit,)
        )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return {"reports": rows}


@router.get("/reports/{report_id}")
async def get_report(report_id: str):
    conn, cur = get_db_cursor()
    cur.execute("SELECT * FROM sg_reports WHERE id = %s", (report_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        raise HTTPException(404, "Report not found")
    return dict(row)


# ═══════════════════════════════════════════════════════
# PORTFOLIO — Paper trading
# ═══════════════════════════════════════════════════════
class CreatePortfolioReq(BaseModel):
    name: str
    initial_capital: float = 100000

class TradeReq(BaseModel):
    symbol: str
    side: str  # buy, sell
    quantity: float
    price: Optional[float] = None  # market if None

@router.post("/portfolio/create")
async def create_portfolio(body: CreatePortfolioReq):
    pid = str(uuid.uuid4()).replace("-", "")[:20]
    conn, cur = get_db_cursor()
    cur.execute(
        "INSERT INTO sg_portfolios (id, name, cash_balance) VALUES (%s, %s, %s) RETURNING id, name, cash_balance",
        (pid, body.name, body.initial_capital)
    )
    result = dict(cur.fetchone())
    conn.commit()
    conn.close()
    return {"status": "ok", "portfolio": result}


@router.post("/portfolio/{portfolio_id}/trade")
async def paper_trade(portfolio_id: str, body: TradeReq):
    """Execute paper trade with server-side validation."""
    conn, cur = get_db_cursor()

    # Get portfolio
    cur.execute("SELECT * FROM sg_portfolios WHERE id = %s", (portfolio_id,))
    portfolio = cur.fetchone()
    if not portfolio:
        conn.close()
        raise HTTPException(404, "Portfolio not found")

    # Get current price if not specified
    price = body.price
    if not price:
        quotes = await fetch_quote([body.symbol.upper()])
        if not quotes:
            conn.close()
            raise HTTPException(400, f"Cannot get price for {body.symbol}")
        price = quotes[0]["price"]

    total = body.quantity * price
    sym = body.symbol.upper()

    if body.side == "buy":
        cur.execute("SELECT cash_balance FROM sg_portfolios WHERE id = %s", (portfolio_id,))
        cash = cur.fetchone()["cash_balance"]
        if cash < total:
            conn.close()
            raise HTTPException(400, f"Insufficient cash. Need ${total:.2f}, have ${cash:.2f}")
        # Deduct cash
        cur.execute("UPDATE sg_portfolios SET cash_balance = cash_balance - %s WHERE id = %s", (total, portfolio_id))
        # Add/update holding
        cur.execute("SELECT * FROM sg_holdings WHERE portfolio_id = %s AND symbol = %s", (portfolio_id, sym))
        holding = cur.fetchone()
        if holding:
            new_qty = holding["quantity"] + body.quantity
            new_cost = (holding["avg_cost"] * holding["quantity"] + total) / new_qty
            cur.execute("UPDATE sg_holdings SET quantity = %s, avg_cost = %s, updated_at = NOW() WHERE id = %s",
                        (new_qty, new_cost, holding["id"]))
        else:
            cur.execute("INSERT INTO sg_holdings (portfolio_id, symbol, quantity, avg_cost) VALUES (%s, %s, %s, %s)",
                        (portfolio_id, sym, body.quantity, price))

    elif body.side == "sell":
        cur.execute("SELECT * FROM sg_holdings WHERE portfolio_id = %s AND symbol = %s", (portfolio_id, sym))
        holding = cur.fetchone()
        if not holding or holding["quantity"] < body.quantity:
            conn.close()
            raise HTTPException(400, f"Insufficient shares of {sym}")
        # Add cash
        proceeds = body.quantity * price
        cur.execute("UPDATE sg_portfolios SET cash_balance = cash_balance + %s WHERE id = %s", (proceeds, portfolio_id))
        # Update holding
        new_qty = holding["quantity"] - body.quantity
        if new_qty > 0:
            cur.execute("UPDATE sg_holdings SET quantity = %s, updated_at = NOW() WHERE id = %s", (new_qty, holding["id"]))
        else:
            cur.execute("DELETE FROM sg_holdings WHERE id = %s", (holding["id"]))

    # Record trade
    trade_id = str(uuid.uuid4()).replace("-", "")[:20]
    cur.execute(
        "INSERT INTO sg_trades (id, portfolio_id, symbol, side, quantity, price) VALUES (%s, %s, %s, %s, %s, %s)",
        (trade_id, portfolio_id, sym, body.side, body.quantity, price)
    )

    conn.commit()
    conn.close()
    return {"status": "ok", "trade_id": trade_id, "symbol": sym, "side": body.side,
            "quantity": body.quantity, "price": price, "total": total}


@router.get("/portfolio/{portfolio_id}")
async def get_portfolio(portfolio_id: str):
    """Get portfolio with holdings and current values."""
    conn, cur = get_db_cursor()
    cur.execute("SELECT * FROM sg_portfolios WHERE id = %s", (portfolio_id,))
    portfolio = cur.fetchone()
    if not portfolio:
        conn.close()
        raise HTTPException(404, "Portfolio not found")

    cur.execute("SELECT * FROM sg_holdings WHERE portfolio_id = %s", (portfolio_id,))
    holdings = [dict(r) for r in cur.fetchall()]
    conn.close()

    # Get current prices
    symbols = [h["symbol"] for h in holdings]
    quotes = await fetch_quote(symbols) if symbols else []

    total_value = float(portfolio["cash_balance"])
    enriched = []
    for h in holdings:
        q = next((x for x in quotes if x["symbol"] == h["symbol"]), None)
        current_price = q["price"] if q else h["avg_cost"]
        market_value = h["quantity"] * current_price
        pnl = (current_price - h["avg_cost"]) * h["quantity"]
        pnl_pct = ((current_price / h["avg_cost"]) - 1) * 100 if h["avg_cost"] > 0 else 0
        enriched.append({
            **h,
            "current_price": current_price,
            "market_value": round(market_value, 2),
            "pnl": round(pnl, 2),
            "pnl_pct": round(pnl_pct, 2),
        })
        total_value += market_value

    return {
        "portfolio": dict(portfolio),
        "holdings": enriched,
        "total_value": round(total_value, 2),
        "total_pnl": round(total_value - float(portfolio["cash_balance"]) - sum(h["avg_cost"] * h["quantity"] for h in holdings), 2),
    }


# ═══════════════════════════════════════════════════════
# BACKTESTING
# ═══════════════════════════════════════════════════════
class BacktestReq(BaseModel):
    symbols: list
    strategy: str = "score_based"  # score_based, ma_cross, momentum
    start_date: str
    end_date: str
    initial_capital: float = 100000

@router.post("/backtest")
async def run_backtest(body: BacktestReq):
    """Run historical backtest."""
    import asyncio
    from datetime import datetime as dt

    capital = body.initial_capital
    trades = []
    positions = {}

    # Fetch historical data for each symbol
    for sym in body.symbols:
        candles_data = await fetch_yahoo_chart(sym, period="2y")
        candles = candles_data.get("candles", [])
        if not candles:
            continue

        for i, c in enumerate(candles):
            date_str = c["t"]
            if date_str < body.start_date or date_str > body.end_date:
                continue

            closes = [x["c"] for x in candles[:i+1]]
            if len(closes) < 50:
                continue

            # Strategy: MA crossover
            if body.strategy == "ma_cross":
                ma20 = sum(closes[-20:]) / 20
                ma50 = sum(closes[-50:]) / 50
                if ma20 > ma50 and sym not in positions:
                    # Buy
                    shares = int(capital * 0.2 / c["c"])
                    if shares > 0:
                        cost = shares * c["c"]
                        capital -= cost
                        positions[sym] = {"qty": shares, "cost": c["c"]}
                        trades.append({"date": date_str, "symbol": sym, "side": "buy", "qty": shares, "price": c["c"]})
                elif ma20 < ma50 and sym in positions:
                    # Sell
                    shares = positions[sym]["qty"]
                    proceeds = shares * c["c"]
                    capital += proceeds
                    trades.append({"date": date_str, "symbol": sym, "side": "sell", "qty": shares, "price": c["c"]})
                    del positions[sym]

    # Close remaining positions
    for sym, pos in positions.items():
        candles_data = await fetch_yahoo_chart(sym, period="1mo")
        candles = candles_data.get("candles", [])
        if candles:
            last_price = candles[-1]["c"]
            capital += pos["qty"] * last_price

    total_return = ((capital / body.initial_capital) - 1) * 100

    # Calculate metrics
    result = {
        "status": "ok",
        "initial_capital": body.initial_capital,
        "final_value": round(capital, 2),
        "total_return_pct": round(total_return, 2),
        "total_trades": len(trades),
        "strategy": body.strategy,
        "symbols": body.symbols,
        "period": f"{body.start_date} to {body.end_date}",
        "trades": trades[:50],  # Limit output
    }

    # Save
    bt_id = str(uuid.uuid4()).replace("-", "")[:20]
    try:
        conn, cur = get_db_cursor()
        cur.execute(
            """INSERT INTO sg_backtests (id, strategy, symbols, start_date, end_date, initial_capital, final_value, metrics_json, trades_json)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (bt_id, body.strategy, json.dumps(body.symbols), body.start_date, body.end_date,
             body.initial_capital, capital, json.dumps({"return_pct": total_return}), json.dumps(trades[:50]))
        )
        conn.commit()
        conn.close()
    except Exception as e:
        logger.error(f"Backtest save error: {e}")

    return result


# ═══════════════════════════════════════════════════════
# ALERTS
# ═══════════════════════════════════════════════════════
class AlertReq(BaseModel):
    symbol: str
    alert_type: str  # price, news, score_change
    condition: dict  # {"operator": "above", "value": 200}

@router.post("/alerts")
async def create_alert(body: AlertReq):
    conn, cur = get_db_cursor()
    cur.execute(
        "INSERT INTO sg_alerts (symbol, alert_type, condition) VALUES (%s, %s, %s) RETURNING id, symbol, alert_type, condition, status",
        (body.symbol.upper(), body.alert_type, json.dumps(body.condition))
    )
    result = dict(cur.fetchone())
    conn.commit()
    conn.close()
    return {"status": "ok", "alert": result}


@router.get("/alerts")
async def list_alerts(status: str = "active"):
    conn, cur = get_db_cursor()
    cur.execute("SELECT * FROM sg_alerts WHERE status = %s ORDER BY created_at DESC", (status,))
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return {"alerts": rows}


# ═══════════════════════════════════════════════════════
# WATCHLIST
# ═══════════════════════════════════════════════════════
@router.get("/watchlist")
async def get_watchlist():
    """Get default watchlist with current quotes."""
    quotes = await fetch_quote(DEFAULT_WATCHLIST)
    return {"watchlist": quotes}


@router.get("/screener")
async def screener(
    min_price: float = 0,
    max_price: float = 10000,
    min_score: int = 0,
    sort: str = "pct",
):
    """Screen stocks by price and optionally score."""
    all_stocks = DEFAULT_WATCHLIST + [
        "JPM", "V", "JNJ", "WMT", "PG", "UNH", "HD", "MA", "DIS",
        "NFLX", "BAC", "XOM", "CVX", "PFE", "KO", "PEP", "INTC", "AMD", "CRM"
    ]
    quotes = await fetch_quote(all_stocks)
    filtered = [q for q in quotes if min_price <= q["price"] <= max_price]
    reverse = sort in ["pct", "price", "change"]
    filtered.sort(key=lambda x: x.get(sort, 0), reverse=reverse)
    return {"total": len(filtered), "stocks": filtered}
