"""Per-run budget guard (Week 2, Day 2).

Each tier has a USD budget and a token cap per run. Spend is read from app.gateway_usage, so
it survives gateway restarts. Calls without a run_id (ad-hoc, smoke tests) are not budgeted.
The check runs before the call, so a run can overshoot its budget by one call.
"""

from __future__ import annotations

import uuid

from analytics_agent.core.config import GatewayTierConfig
from analytics_agent.core.errors import BudgetExceededError
from analytics_agent.core.logging import get_logger
from analytics_agent.gateway import usage

log = get_logger(__name__)


def check(run_id: uuid.UUID | None, tier: str, cfg: GatewayTierConfig) -> None:
    if run_id is None:
        return
    try:
        cost, tokens = usage.run_spend(run_id, tier)
    except Exception as exc:  # fail open: a usage-table outage must not stop every call
        log.warning("budget_check_failed", error=type(exc).__name__)
        return
    if cost >= cfg.per_run_budget_usd or tokens >= cfg.per_run_max_tokens:
        log.warning("budget_exceeded", tier=tier, cost=cost, tokens=tokens)
        raise BudgetExceededError(
            f"run budget exhausted for tier '{tier}'",
            details={
                "tier": tier,
                "spent_usd": round(cost, 6),
                "budget_usd": cfg.per_run_budget_usd,
                "spent_tokens": tokens,
                "max_tokens": cfg.per_run_max_tokens,
            },
        )
