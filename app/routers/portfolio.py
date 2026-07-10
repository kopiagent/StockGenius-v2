"""
Portfolio management router — read-only manual position tracker.
Write endpoints (add/remove) are DISABLED until user authentication is implemented.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException

from app.models.schemas import Portfolio, Position

logger = logging.getLogger(__name__)
router = APIRouter()

# ─── WARNING: No user isolation ────────
# Portfolio endpoints are READ-ONLY until auth is implemented.
# Do NOT enable write endpoints (add/remove) in a multi-user environment.
WRITE_ENABLED = False


@router.get("/portfolio", response_model=Portfolio)
async def get_portfolio() -> Portfolio:
    """Get the current portfolio with live prices and P&L.
    
    NOTE: Currently returns empty portfolio — no persistent positions stored.
    This is a manual position tracker, NOT paper trading.
    Full paper trading with cash accounts requires user authentication.
    """
    return Portfolio()


@router.post("/portfolio/add")
async def add_position(req: dict) -> dict:
    """DISABLED — requires authentication + user isolation."""
    raise HTTPException(
        status_code=503,
        detail="Portfolio write endpoints are disabled until user authentication is implemented. "
               "See P0/P1 issue tracker for details.",
    )


@router.delete("/portfolio/remove")
async def remove_position(req: dict) -> dict:
    """DISABLED — requires authentication + user isolation."""
    raise HTTPException(
        status_code=503,
        detail="Portfolio write endpoints are disabled until user authentication is implemented.",
    )
