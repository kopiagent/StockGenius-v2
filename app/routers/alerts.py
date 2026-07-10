"""
Alerts router — price and indicator alerts.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.models.db_models import AlertRuleRecord
from app.models.schemas import AlertRule, AlertTrigger
from app.services.data_service import data_service

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/alerts", response_model=list[AlertRule])
async def list_alerts() -> list[AlertRule]:
    """List all alert rules."""
    from app.database import AsyncSessionLocal
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(AlertRuleRecord))
        rows = result.scalars().all()
    return [AlertRule(
        symbol=r.symbol,
        condition=r.condition,
        threshold=r.threshold,
        severity=r.severity,
        message=r.message or "",
        active=r.active,
        triggered=r.triggered,
    ) for r in rows]


@router.post("/alerts", response_model=AlertRule)
async def create_alert(rule: AlertRule) -> AlertRule:
    """Create a new alert rule."""
    from app.database import AsyncSessionLocal
    record = AlertRuleRecord(
        symbol=rule.symbol.upper(),
        condition=rule.condition,
        threshold=rule.threshold,
        severity=rule.severity.value,
        message=rule.message,
        active=rule.active,
    )
    async with AsyncSessionLocal() as session:
        session.add(record)
        await session.commit()
    return rule


@router.delete("/alerts/{symbol}/{condition}")
async def delete_alert(symbol: str, condition: str) -> dict:
    """Delete an alert rule."""
    from app.database import AsyncSessionLocal
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(AlertRuleRecord).where(
                AlertRuleRecord.symbol == symbol.upper(),
                AlertRuleRecord.condition == condition,
            )
        )
        record = result.scalar_one_or_none()
        if not record:
            raise HTTPException(404, "Alert not found")
        await session.delete(record)
        await session.commit()
    return {"status": "deleted"}


@router.post("/alerts/check", response_model=list[AlertTrigger])
async def check_alerts() -> list[AlertTrigger]:
    """Check all active alerts against current market data."""
    from datetime import datetime, timezone
    from app.database import AsyncSessionLocal

    triggers: list[AlertTrigger] = []

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(AlertRuleRecord).where(
                AlertRuleRecord.active == True,
                AlertRuleRecord.triggered == False,
            )
        )
        rules = result.scalars().all()

    if not rules:
        return []

    symbols = list({r.symbol for r in rules})
    quotes = await data_service.get_quotes(symbols)
    price_map = {q["symbol"]: q for q in quotes}

    for rule in rules:
        quote = price_map.get(rule.symbol)
        if not quote:
            continue
        current = quote.get("price", 0)

        triggered = False
        if rule.condition == "price_above" and current >= rule.threshold:
            triggered = True
        elif rule.condition == "price_below" and current <= rule.threshold:
            triggered = True

        if triggered:
            triggers.append(AlertTrigger(
                symbol=rule.symbol,
                condition=rule.condition,
                threshold=rule.threshold,
                current_value=current,
                severity=rule.severity,
                message=rule.message or f"{rule.symbol} {rule.condition} {rule.threshold}",
                timestamp=datetime.now(timezone.utc).isoformat(),
            ))
            # Mark as triggered
            rule.triggered = True

    # Save triggered status
    if triggers:
        async with AsyncSessionLocal() as session:
            for rule in rules:
                if rule.triggered:
                    session.merge(rule)
            await session.commit()

    return triggers
