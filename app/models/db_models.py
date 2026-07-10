"""
SQLAlchemy ORM models for StockGenius v2.
All tables use the eve_finance database.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase

# NOTE: We use psycopg2 directly. async_engine is a no-op stub.
async_engine = None


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AnalysisRecord(Base):
    """Persistent analysis records — every analysis run is stored here."""
    __tablename__ = "sg_analysis_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(20), nullable=False, index=True)
    verdict = Column(String(20), nullable=False)
    composite_score = Column(Float, nullable=False)
    confidence = Column(Float, default=0.5)
    price_target_3m = Column(Float, nullable=True)
    price_target_1y = Column(Float, nullable=True)
    scoring_data = Column(JSON, nullable=True)
    bull_case = Column(Text, nullable=True)
    bear_case = Column(Text, nullable=True)
    risk_assessment = Column(Text, nullable=True)
    judge_summary = Column(Text, nullable=True)
    full_report = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, index=True)


class PortfolioPosition(Base):
    """User portfolio positions."""
    __tablename__ = "sg_portfolio_positions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(20), nullable=False, index=True)
    shares = Column(Float, nullable=False)
    avg_price = Column(Float, nullable=False)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class AlertRuleRecord(Base):
    """Alert rules stored in DB."""
    __tablename__ = "sg_alert_rules"

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(20), nullable=False, index=True)
    condition = Column(String(50), nullable=False)
    threshold = Column(Float, nullable=False)
    severity = Column(String(20), default="MEDIUM")
    message = Column(Text, nullable=True)
    active = Column(Boolean, default=True)
    triggered = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class BacktestRecord(Base):
    """Backtest results archive."""
    __tablename__ = "sg_backtest_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(20), nullable=False, index=True)
    strategy = Column(String(50), nullable=False)
    initial_capital = Column(Float, nullable=False)
    final_value = Column(Float, nullable=False)
    total_return_pct = Column(Float, nullable=False)
    max_drawdown = Column(Float, default=0.0)
    sharpe_ratio = Column(Float, nullable=True)
    num_trades = Column(Integer, default=0)
    results_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, index=True)


class CacheEntry(Base):
    """Custom key-value cache entries (supplements Redis)."""
    __tablename__ = "sg_cache_entries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    key = Column(String(500), nullable=False, unique=True, index=True)
    value = Column(Text, nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)
