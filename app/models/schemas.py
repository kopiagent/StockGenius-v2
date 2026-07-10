"""Pydantic models — request/response schemas for all API endpoints."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


# ══════════════════════════════════════════════════════════════════════
#  Enums
# ══════════════════════════════════════════════════════════════════════

class Verdict(str, Enum):
    STRONG_BUY = "STRONG BUY"
    BUY = "BUY"
    HOLD = "HOLD"
    SELL = "SELL"
    STRONG_SELL = "STRONG SELL"


class Severity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


# ══════════════════════════════════════════════════════════════════════
#  Market Data Schemas
# ══════════════════════════════════════════════════════════════════════

class Candle(BaseModel):
    """Single OHLCV candle."""
    t: str = Field(..., description="Timestamp label (e.g. '07/10')")
    o: float = Field(..., description="Open price")
    h: float = Field(..., description="High price")
    l: float = Field(..., description="Low price")
    c: float = Field(..., description="Close price")
    v: int = Field(0, description="Volume")


class Quote(BaseModel):
    """Real-time stock quote."""
    symbol: str
    name: str = ""
    price: float
    change: float = 0.0
    pct: float = 0.0
    dayHigh: Optional[float] = None
    dayLow: Optional[float] = None
    volume: Optional[int] = None
    week52High: Optional[float] = None
    week52Low: Optional[float] = None
    longName: Optional[str] = None
    spark: list[float] = Field(default_factory=list)


class MarketOverview(BaseModel):
    """Top-level market overview response."""
    indices: list[Quote] = Field(default_factory=list)
    watchlist: list[Quote] = Field(default_factory=list)
    updated: str = ""


class TechnicalIndicators(BaseModel):
    """Computed technical indicators."""
    ma20: Optional[float] = None
    ma50: Optional[float] = None
    above_ma20: Optional[bool] = None
    above_ma50: Optional[bool] = None
    rsi: Optional[float] = None
    macd: Optional[float] = None
    macd_signal: Optional[float] = None
    boll_upper: Optional[float] = None
    boll_lower: Optional[float] = None
    boll_mid: Optional[float] = None


class Fundamentals(BaseModel):
    """Stock fundamentals response."""
    symbol: str
    price: float = 0.0
    dayHigh: Optional[float] = None
    dayLow: Optional[float] = None
    volume: Optional[int] = None
    week52High: Optional[float] = None
    week52Low: Optional[float] = None
    longName: Optional[str] = None
    exchange: Optional[str] = None
    marketCap: Any = "N/A"
    pe: Any = "N/A"
    eps: Any = "N/A"
    revenue: Any = "N/A"
    sector: Any = "N/A"
    industry: Any = "N/A"
    beta: Any = "N/A"
    divYield: Any = "N/A"
    profitMargin: Any = "N/A"
    description: str = ""
    technical: TechnicalIndicators = Field(default_factory=TechnicalIndicators)


class ChartResponse(BaseModel):
    """Chart data response."""
    candles: list[Candle] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)


# ══════════════════════════════════════════════════════════════════════
#  Scoring Schemas
# ══════════════════════════════════════════════════════════════════════

class ScoreFactor(BaseModel):
    """Individual scoring factor within a dimension."""
    name: str
    value: Any
    impact: str = Field("", description="positive | negative | neutral")
    detail: str = ""


class DimensionScore(BaseModel):
    """Score for a single dimension (0-100)."""
    score: float = Field(..., ge=0, le=100, description="Dimension score 0-100")
    confidence: float = Field(..., ge=0, le=1, description="Confidence 0-1")
    factors: list[ScoreFactor] = Field(default_factory=list)
    label: str = Field("", description="Human-readable label")


class CompositeScore(BaseModel):
    """Final composite score combining all 8 dimensions."""
    overall: float = Field(..., ge=0, le=100, description="Overall composite score 0-100")
    technical: DimensionScore
    fundamental: DimensionScore
    valuation: DimensionScore
    news: DimensionScore
    sentiment: DimensionScore
    macro: DimensionScore
    options: DimensionScore
    institution: DimensionScore
    weights: dict[str, float] = Field(default_factory=dict)
    computed_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


# ══════════════════════════════════════════════════════════════════════
#  Agent Schemas
# ══════════════════════════════════════════════════════════════════════

class AgentResult(BaseModel):
    """Standardized output from any agent in the pipeline."""
    agent_name: str
    content: str = ""
    score_adjustment: float = 0.0
    confidence: float = 0.5
    key_points: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class AnalysisReport(BaseModel):
    """Full analysis report combining scoring + agents."""
    symbol: str
    verdict: Verdict = Verdict.HOLD
    composite_score: float = Field(50.0, ge=0, le=100)
    confidence: float = Field(0.5, ge=0, le=1)
    price_target_3m: Optional[float] = None
    price_target_1y: Optional[float] = None
    scoring: CompositeScore
    bull_case: AgentResult
    bear_case: AgentResult
    risk_assessment: AgentResult
    compliance: AgentResult
    judge_summary: AgentResult
    fundamentals: Optional[Fundamentals] = None
    candles: list[Candle] = Field(default_factory=list)
    generated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


# ══════════════════════════════════════════════════════════════════════
#  Portfolio Schemas
# ══════════════════════════════════════════════════════════════════════

class Position(BaseModel):
    """Portfolio position."""
    symbol: str
    shares: float
    avg_price: float
    current_price: float = 0.0
    market_value: float = 0.0
    pnl: float = 0.0
    pnl_pct: float = 0.0
    weight: float = 0.0


class Portfolio(BaseModel):
    """Full portfolio."""
    positions: list[Position] = Field(default_factory=list)
    total_value: float = 0.0
    total_pnl: float = 0.0
    total_pnl_pct: float = 0.0


class AddPositionRequest(BaseModel):
    """Request to add a position to portfolio."""
    symbol: str
    shares: float = Field(..., gt=0)
    avg_price: float = Field(..., gt=0)


class RemovePositionRequest(BaseModel):
    """Request to remove a position."""
    symbol: str


# ══════════════════════════════════════════════════════════════════════
#  Backtest Schemas
# ══════════════════════════════════════════════════════════════════════

class BacktestRequest(BaseModel):
    """Backtest parameters."""
    symbol: str
    strategy: str = Field("mean_reversion", description="Strategy name")
    start_date: str = Field("2024-01-01")
    end_date: str = Field("2025-01-01")
    initial_capital: float = Field(10000, gt=0)
    params: dict[str, Any] = Field(default_factory=dict)


class BacktestResult(BaseModel):
    """Backtest results."""
    symbol: str
    strategy: str
    initial_capital: float
    final_value: float
    total_return: float
    total_return_pct: float
    max_drawdown: float
    sharpe_ratio: Optional[float] = None
    num_trades: int = 0
    trades: list[dict[str, Any]] = Field(default_factory=list)
    equity_curve: list[float] = Field(default_factory=list)


# ══════════════════════════════════════════════════════════════════════
#  Alert Schemas
# ══════════════════════════════════════════════════════════════════════

class AlertRule(BaseModel):
    """Alert rule definition."""
    symbol: str
    condition: str = Field(..., description="price_above, price_below, rsi_above, rsi_below")
    threshold: float
    severity: Severity = Severity.MEDIUM
    message: str = ""
    active: bool = True
    triggered: bool = False


class AlertTrigger(BaseModel):
    """A triggered alert."""
    symbol: str
    condition: str
    threshold: float
    current_value: float
    severity: Severity
    message: str
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


# ═══════════════════════════════════════════════════ / ═══════════════════
#  Report Schemas
# ══════════════════════════════════════════════════════════════════════

class ReportRequest(BaseModel):
    """Request to generate a report."""
    symbol: str
    format: str = Field("json", description="json | markdown | pdf")
    include_charts: bool = True
    include_backtest: bool = False


class ReportResponse(BaseModel):
    """Report response."""
    symbol: str
    format: str
    content: str
    generated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


# ══════════════════════════════════════════════════════════════════════
#  Screener Schemas
# ══════════════════════════════════════════════════════════════════════

class ScreenerRequest(BaseModel):
    """Stock screener parameters."""
    sector: Optional[str] = None
    min_price: float = 0
    max_price: float = 10000
    min_score: float = 0
    sort: str = "pct"


class ScreenerResult(BaseModel):
    """Screener response."""
    total: int
    stocks: list[Quote] = Field(default_factory=list)


# ══════════════════════════════════════════════════════════════════════
#  Generic
# ══════════════════════════════════════════════════════════════════════

class ErrorResponse(BaseModel):
    """Standard error response."""
    detail: str
    code: str = "error"
