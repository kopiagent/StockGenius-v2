"""Backtest router — historical strategy testing."""
from __future__ import annotations

import logging

from fastapi import APIRouter

from app.models.schemas import BacktestRequest, BacktestResult
from app.services.backtest_service import backtest_service

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/backtest", response_model=BacktestResult)
async def run_backtest(req: BacktestRequest) -> BacktestResult:
    """Run a historical strategy backtest."""
    result = await backtest_service.run_backtest(
        symbol=req.symbol,
        strategy=req.strategy,
        start_date=req.start_date,
        end_date=req.end_date,
        initial_capital=req.initial_capital,
        params=req.params,
    )
    return result


@router.get("/backtest/strategies")
async def list_strategies() -> dict:
    """List available backtest strategies."""
    return {
        "strategies": [
            {
                "name": "mean_reversion",
                "description": "RSI-based buy (oversold) / sell (overbought)",
                "params": {"rsi_period": 14, "oversold": 30, "overbought": 70},
            },
            {
                "name": "momentum",
                "description": "Moving average crossover (MA20 vs MA50)",
                "params": {"fast_period": 20, "slow_period": 50},
            },
            {
                "name": "buy_hold",
                "description": "Buy on day 1, hold forever (baseline)",
                "params": {},
            },
        ]
    }
