"""SQL validator node: policy rules, then an EXPLAIN cost estimate (Week 3, Day 4)."""

from __future__ import annotations

import json

from sqlalchemy.exc import DataError, ProgrammingError

from analytics_agent.core.config import get_settings
from analytics_agent.db.session import get_ro_engine
from analytics_agent.guardrails.sql_guard import check_sql
from analytics_agent.schemas.sql import ValidationReport


def explain_cost(sql: str) -> float:
    """Planner's total cost, as agent_ro. EXPLAIN without ANALYZE does not run the query."""
    with get_ro_engine().connect() as conn:
        raw = (
            conn.execution_options(no_parameters=True)  # keeps '%' in LIKE patterns intact
            .exec_driver_sql(f"EXPLAIN (FORMAT JSON) {sql}")
            .scalar()
        )
    plan = json.loads(raw) if isinstance(raw, str) else raw
    return float(plan[0]["Plan"]["Total Cost"])


def _failed(violations: list[str]) -> dict:
    return {"validation": ValidationReport(passed=False, violations=violations)}


def sql_validator(state: dict) -> dict:
    sql = state["sql_candidates"][-1].sql
    violations = check_sql(sql, get_settings().sql_policy)
    if violations:  # never send rejected SQL to the database, not even for EXPLAIN
        return _failed(violations)
    try:
        cost = explain_cost(sql)
    except (ProgrammingError, DataError) as exc:  # unknown column, type mismatch, ...
        return _failed([f"explain_error:{str(exc.orig).splitlines()[0]}"])
    return {
        "validation": ValidationReport(
            passed=True,
            estimated_cost=cost,
            needs_approval=cost > get_settings().thresholds.approval_cost,
        )
    }
