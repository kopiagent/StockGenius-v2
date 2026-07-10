"""
Backtest Service — Historical strategy testing engine.

Supports multiple strategies:
  - mean_reversion: RSI-based buy/sell signals
  - momentum: MA crossover signals
  - buy_hold: baseline comparison

Computes: total return, max drawdown, Sharpe ratio, equity curve.
"""
from __future__ import annotations

import logging
import math
from typing import Any

from app.models.schemas import BacktestResult
from app.services.data_service import data_service

logger = logging.getLogger(__name__)


class BacktestService:
    """Historical strategy backtesting engine."""

    async def run_backtest(
        self,
        symbol: str,
        strategy: str = "mean_reversion",
        start_date: str = "2024-01-01",
        end_date: str = "2025-01-01",
        initial_capital: float = 10000,
        params: dict[str, Any] | None = None,
    ) -> BacktestResult:
        """
        Run a backtest for the given symbol and strategy.

        Args:
            symbol: Stock ticker.
            strategy: Strategy name (mean_reversion, momentum, buy_hold).
            start_date: Backtest start (YYYY-MM-DD).
            end_date: Backtest end (YYYY-MM-DD).
            initial_capital: Starting capital in dollars.
            params: Strategy-specific parameters.

        Returns:
            BacktestResult with performance metrics.
        """
        sym = symbol.upper()
        params = params or {}

        # Fetch historical data
        chart = await data_service.get_chart(sym, period="1y")
        candles = chart.get("candles", [])
        closes = [c["c"] for c in candles if c.get("c")]

        if len(closes) < 30:
            return BacktestResult(
                symbol=sym, strategy=strategy,
                initial_capital=initial_capital,
                final_value=initial_capital,
                total_return=0, total_return_pct=0,
                max_drawdown=0, num_trades=0,
            )

        # Generate signals based on strategy
        if strategy == "mean_reversion":
            signals = self._mean_reversion_signals(closes, params)
        elif strategy == "momentum":
            signals = self._momentum_signals(closes, params)
        else:
            signals = self._buy_hold_signals(closes)

        # Run the backtest
        result = self._execute_backtest(
            sym, strategy, closes, signals, initial_capital
        )
        return result

    def _mean_reversion_signals(
        self, closes: list[float], params: dict[str, Any]
    ) -> list[int]:
        """
        Mean reversion strategy using RSI.
        Buy when RSI < oversold (default 30), sell when RSI > overbought (default 70).
        Returns list of signals: 1=buy, -1=sell, 0=hold.
        """
        rsi_period = params.get("rsi_period", 14)
        oversold = params.get("oversold", 30)
        overbought = params.get("overbought", 70)

        signals = [0] * len(closes)
        for i in range(rsi_period, len(closes)):
            rsi = self._compute_rsi(closes[:i + 1], rsi_period)
            if rsi and rsi < oversold:
                signals[i] = 1
            elif rsi and rsi > overbought:
                signals[i] = -1
        return signals

    def _momentum_signals(
        self, closes: list[float], params: dict[str, Any]
    ) -> list[int]:
        """
        Momentum strategy using MA crossover.
        Buy when MA20 > MA50, sell when MA20 < MA50.
        """
        fast = params.get("fast_period", 20)
        slow = params.get("slow_period", 50)
        signals = [0] * len(closes)

        for i in range(slow, len(closes)):
            ma_fast = sum(closes[i - fast + 1:i + 1]) / fast
            ma_slow = sum(closes[i - slow + 1:i + 1]) / slow
            if ma_fast > ma_slow:
                signals[i] = 1
            else:
                signals[i] = -1
        return signals

    def _buy_hold_signals(self, closes: list[float]) -> list[int]:
        """Buy and hold — buy on day 1, never sell."""
        signals = [0] * len(closes)
        if signals:
            signals[0] = 1
        return signals

    def _execute_backtest(
        self,
        symbol: str,
        strategy: str,
        closes: list[float],
        signals: list[int],
        initial_capital: float,
    ) -> BacktestResult:
        """Execute trades based on signals and compute metrics."""
        cash = initial_capital
        shares = 0.0
        equity_curve: list[float] = []
        trades: list[dict[str, Any]] = []

        for i, (price, signal) in enumerate(zip(closes, signals)):
            # Execute buy
            if signal == 1 and cash > 0:
                shares_bought = cash / price
                shares += shares_bought
                trades.append({
                    "day": i, "action": "BUY",
                    "price": round(price, 2),
                    "shares": round(shares_bought, 4),
                    "value": round(cash, 2),
                })
                cash = 0.0

            # Execute sell
            elif signal == -1 and shares > 0:
                proceeds = shares * price
                trades.append({
                    "day": i, "action": "SELL",
                    "price": round(price, 2),
                    "shares": round(shares, 4),
                    "value": round(proceeds, 2),
                })
                cash += proceeds
                shares = 0.0

            # Track equity
            equity = cash + shares * price
            equity_curve.append(round(equity, 2))

        # Close any open position at last price
        final_value = cash + shares * closes[-1] if closes else initial_capital

        # Compute metrics
        total_return = final_value - initial_capital
        total_return_pct = (total_return / initial_capital * 100) if initial_capital else 0

        max_drawdown = self._max_drawdown(equity_curve)
        sharpe = self._sharpe_ratio(equity_curve)

        return BacktestResult(
            symbol=symbol,
            strategy=strategy,
            initial_capital=initial_capital,
            final_value=round(final_value, 2),
            total_return=round(total_return, 2),
            total_return_pct=round(total_return_pct, 2),
            max_drawdown=round(max_drawdown, 4),
            sharpe_ratio=round(sharpe, 2) if sharpe else None,
            num_trades=len(trades),
            trades=trades,
            equity_curve=equity_curve,
        )

    def _compute_rsi(self, closes: list[float], period: int = 14) -> float | None:
        """Compute RSI for a window."""
        if len(closes) < period + 1:
            return None
        gains, losses = [], []
        for i in range(1, period + 1):
            diff = closes[i] - closes[i - 1]
            gains.append(max(diff, 0))
            losses.append(max(-diff, 0))
        avg_gain = sum(gains) / period
        avg_loss = sum(losses) / period
        if avg_loss == 0:
            return 100.0
        rs = avg_gain / avg_loss
        return 100 - (100 / (1 + rs))

    def _max_drawdown(self, equity_curve: list[float]) -> float:
        """Compute maximum drawdown from an equity curve."""
        if not equity_curve:
            return 0.0
        peak = equity_curve[0]
        max_dd = 0.0
        for val in equity_curve:
            if val > peak:
                peak = val
            dd = (peak - val) / peak if peak > 0 else 0
            if dd > max_dd:
                max_dd = dd
        return max_dd

    def _sharpe_ratio(
        self, equity_curve: list[float], risk_free: float = 0.04
    ) -> float | None:
        """Compute annualized Sharpe ratio from equity curve."""
        if len(equity_curve) < 2:
            return None
        returns = [
            (equity_curve[i] / equity_curve[i - 1] - 1)
            for i in range(1, len(equity_curve))
            if equity_curve[i - 1] > 0
        ]
        if not returns:
            return None
        avg_return = sum(returns) / len(returns)
        std = math.sqrt(sum((r - avg_return) ** 2 for r in returns) / len(returns))
        if std == 0:
            return None
        daily_rf = risk_free / 252
        sharpe = (avg_return - daily_rf) / std * math.sqrt(252)
        return sharpe


# ── Module singleton ────────────────────────────────────────────────────
backtest_service = BacktestService()
