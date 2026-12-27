"""SQL validator node: policy rules, then an EXPLAIN cost estimate (Week 3, Days 4-5).

`sql_validator` is the pure check. `make_validate_node` wraps it for the graph: it logs
rejected queries and turns policy violations into guardrail events that end the run.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from sqlalchemy.exc import DataError, ProgrammingError

from analytics_agent.agents.tracking import Tracker
from analytics_agent.core.config import get_settings
from analytics_agent.core.ids import new_query_id
from analytics_agent.db.session import get_ro_engine
from analytics_agent.guardrails.sql_guard import check_sql, is_policy_violation
from analytics_agent.schemas.guardrails import GuardrailEvent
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


def make_validate_node(tracker: Tracker) -> Callable[[dict], dict]:
    def validate(state: dict) -> dict:
        out = sql_validator(state)
        report = out["validation"]
        if report.passed:
            return out  # the executor records the query once it has run
        candidate = state["sql_candidates"][-1]
        tracker.record_query(
            run_id=state["run_id"],
            query_id=new_query_id(),
            sql=candidate.sql,
            validated=False,
            validation_report=report.model_dump(),
            error="; ".join(report.violations) or "rejected by the validator",
        )
        events = [
            GuardrailEvent(
                stage="sql",
                rule=v,
                action="block",
                details={"sql": candidate.sql, "attempt": candidate.attempt},
            )
            for v in report.violations
            if is_policy_violation(v)
        ]
        if events:
            out["guardrail_events"] = events
        return out

    return validate
