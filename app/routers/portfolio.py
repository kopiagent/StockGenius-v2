"""
Portfolio management router — positions, P&L tracking.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.database import get_db_dep
from app.models.db_models import PortfolioPosition
from app.models.schemas import AddPositionRequest, Portfolio, Position, RemovePositionRequest
from app.services.data_service import data_service

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/portfolio", response_model=Portfolio)
async def get_portfolio() -> Portfolio:
    """Get the current portfolio with live prices and P&L."""
    positions: list[Position] = []
    total_value = 0.0
    total_cost = 0.0

    async with get_db_dep() as _:
        pass  # session opened for connection validation

    # Read positions from DB directly
    from app.database import AsyncSessionLocal
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(PortfolioPosition))
        rows = result.scalars().all()

    if not rows:
        return Portfolio()

    # Fetch live prices
    symbols = [r.symbol for r in rows]
    quotes = await data_service.get_quotes(symbols)
    price_map = {q["symbol"]: q.get("price", 0) for q in quotes}

    for row in rows:
        current_price = price_map.get(row.symbol, row.avg_price)
        market_value = row.shares * current_price
        cost_basis = row.shares * row.avg_price
        pnl = market_value - cost_basis
        pnl_pct = (pnl / cost_basis * 100) if cost_basis else 0

        positions.append(Position(
            symbol=row.symbol,
            shares=row.shares,
            avg_price=row.avg_price,
            current_price=current_price,
            market_value=round(market_value, 2),
            pnl=round(pnl, 2),
            pnl_pct=round(pnl_pct, 2),
            weight=0,  # Computed after total
        ))
        total_value += market_value
        total_cost += cost_basis

    # Compute weights
    for p in positions:
        p.weight = round(p.market_value / total_value * 100, 2) if total_value else 0

    total_pnl = total_value - total_cost
    total_pnl_pct = (total_pnl / total_cost * 100) if total_cost else 0

    return Portfolio(
        positions=sorted(positions, key=lambda p: p.market_value, reverse=True),
        total_value=round(total_value, 2),
        total_pnl=round(total_pnl, 2),
        total_pnl_pct=round(total_pnl_pct, 2),
    )


@router.post("/portfolio/add", response_model=Position)
async def add_position(req: AddPositionRequest) -> Position:
    """Add or update a position in the portfolio."""
    from app.database import AsyncSessionLocal
    sym = req.symbol.upper()

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(PortfolioPosition).where(PortfolioPosition.symbol == sym)
        )
        existing = result.scalar_one_or_none()

        if existing:
            # Update: weighted average price
            total_shares = existing.shares + req.shares
            total_cost = existing.shares * existing.avg_price + req.shares * req.avg_price
            existing.shares = total_shares
            existing.avg_price = total_cost / total_shares
        else:
            pos = PortfolioPosition(
                symbol=sym,
                shares=req.shares,
                avg_price=req.avg_price,
            )
            session.add(pos)

        await session.commit()

    return Position(
        symbol=sym,
        shares=req.shares,
        avg_price=req.avg_price,
        current_price=0,
    )


@router.delete("/portfolio/remove")
async def remove_position(req: RemovePositionRequest) -> dict:
    """Remove a position from the portfolio."""
    from app.database import AsyncSessionLocal
    sym = req.symbol.upper()

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(PortfolioPosition).where(PortfolioPosition.symbol == sym)
        )
        pos = result.scalar_one_or_none()
        if not pos:
            raise HTTPException(404, f"Position '{sym}' not found")
        await session.delete(pos)
        await session.commit()

    return {"status": "removed", "symbol": sym}
