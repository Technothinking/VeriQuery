"""Usage logging and reporting for the gateway (Week 2, Day 1). Table: app.gateway_usage."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select

from analytics_agent.core.errors import InputRejected
from analytics_agent.core.ids import is_valid_id
from analytics_agent.core.logging import get_logger
from analytics_agent.db.models import GatewayUsage
from analytics_agent.db.session import rw_session
from analytics_agent.schemas.gateway import UsageResponse, UsageRow, UsageTotals

log = get_logger(__name__)


def parse_run_id(run_id: str | None) -> uuid.UUID | None:
    if run_id is None:
        return None
    if not is_valid_id(run_id):
        raise InputRejected("run_id must be a UUID", details={"run_id": run_id})
    return uuid.UUID(run_id)


def log_usage(
    *,
    run_id: uuid.UUID | None,
    caller: str | None,
    tier: str,
    model: str,
    tokens_in: int,
    tokens_out: int,
    cost: float,
    latency_ms: int,
    cache_hit: bool = False,
    fallback_used: bool = False,
    error: str | None = None,
) -> int | None:
    """Insert one row. Best effort: a logging failure must not fail the user's request."""
    try:
        with rw_session() as session:
            row = GatewayUsage(
                run_id=run_id,
                caller=caller,
                task_tier=tier,
                model=model,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                cost=cost,
                latency_ms=latency_ms,
                cache_hit=cache_hit,
                fallback_used=fallback_used,
                error=error,
            )
            session.add(row)
            session.commit()
            return row.id
    except Exception as exc:
        log.warning("gateway_usage_log_failed", error=type(exc).__name__)
        return None


def get_usage(run_id: str | None = None, limit: int = 50) -> UsageResponse:
    rid = parse_run_id(run_id)
    g = GatewayUsage

    agg = select(
        g.task_tier,
        func.count(g.id),
        func.coalesce(func.sum(g.tokens_in), 0),
        func.coalesce(func.sum(g.tokens_out), 0),
        func.coalesce(func.sum(g.cost), 0),
        func.coalesce(func.avg(g.latency_ms), 0),
        func.count(g.id).filter(g.error.is_not(None)),
    ).group_by(g.task_tier)
    recent = select(g).order_by(g.ts.desc(), g.id.desc()).limit(limit)
    if rid is not None:
        agg = agg.where(g.run_id == rid)
        recent = recent.where(g.run_id == rid)

    with rw_session() as session:
        agg_rows = session.execute(agg).all()
        recent_rows = session.scalars(recent).all()

    by_tier: dict[str, UsageTotals] = {}
    for tier, calls, tin, tout, cost, avg_ms, errors in agg_rows:
        by_tier[tier or "unknown"] = UsageTotals(
            calls=int(calls),
            tokens_in=int(tin),
            tokens_out=int(tout),
            cost=float(cost),
            avg_latency_ms=round(float(avg_ms), 1),
            errors=int(errors),
        )

    calls = sum(t.calls for t in by_tier.values())
    totals = UsageTotals(
        calls=calls,
        tokens_in=sum(t.tokens_in for t in by_tier.values()),
        tokens_out=sum(t.tokens_out for t in by_tier.values()),
        cost=sum(t.cost for t in by_tier.values()),
        avg_latency_ms=(
            round(sum(t.avg_latency_ms * t.calls for t in by_tier.values()) / calls, 1)
            if calls
            else 0.0
        ),
        errors=sum(t.errors for t in by_tier.values()),
    )
    rows = [
        UsageRow(
            id=r.id,
            ts=r.ts,
            run_id=str(r.run_id) if r.run_id else None,
            caller=r.caller,
            task_tier=r.task_tier,
            model=r.model,
            tokens_in=r.tokens_in,
            tokens_out=r.tokens_out,
            cost=float(r.cost) if r.cost is not None else None,
            latency_ms=r.latency_ms,
            cache_hit=r.cache_hit,
            fallback_used=r.fallback_used,
            error=r.error,
        )
        for r in recent_rows
    ]
    return UsageResponse(totals=totals, by_tier=by_tier, recent=rows)


def run_spend(run_id: uuid.UUID, tier: str) -> tuple[float, int]:
    """Cost (USD) and tokens (in + out) already spent by one run on one tier."""
    g = GatewayUsage
    stmt = select(
        func.coalesce(func.sum(g.cost), 0),
        func.coalesce(func.sum(func.coalesce(g.tokens_in, 0) + func.coalesce(g.tokens_out, 0)), 0),
    ).where(g.run_id == run_id, g.task_tier == tier)
    with rw_session() as session:
        cost, tokens = session.execute(stmt).one()
    return float(cost), int(tokens)
