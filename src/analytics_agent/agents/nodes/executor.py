"""Executor node (Week 3, Day 5): runs validated SQL as agent_ro and records the query."""

from __future__ import annotations

from collections.abc import Callable

from analytics_agent.agents.tracking import Tracker
from analytics_agent.core.ids import new_query_id
from analytics_agent.schemas.guardrails import GuardrailEvent
from analytics_agent.tools import sql_tool


def make_executor(tracker: Tracker) -> Callable[[dict], dict]:
    def executor(state: dict) -> dict:
        candidate = state["sql_candidates"][-1]
        report = state["validation"]
        query_id = new_query_id()
        result = sql_tool.run_query(candidate.sql, query_id=query_id)
        tracker.record_query(
            run_id=state["run_id"],
            query_id=query_id,
            sql=candidate.sql,
            validated=True,
            validation_report=report.model_dump() if report else None,
            row_count=result.row_count,
            exec_ms=result.exec_ms,
            estimated_cost=report.estimated_cost if report else None,
            error=result.error,
        )
        update: dict = {"results": [result]}
        rule = sql_tool.policy_rule(result.error)
        if rule:  # the database itself enforced an access rule: end the run, no retry
            update["guardrail_events"] = [
                GuardrailEvent(
                    stage="sql",
                    rule=rule,
                    action="block",
                    details={"sql": candidate.sql, "error": result.error},
                )
            ]
        return update

    return executor
