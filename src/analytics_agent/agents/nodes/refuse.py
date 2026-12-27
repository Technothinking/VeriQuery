"""Refuse node (Week 3, Day 5): ends the run when the SQL step gave no usable result.

The messages are fixed text, not model output, so a refusal never depends on the model.
It finishes the run itself (like the clarification exit), so persist does not run.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from analytics_agent.agents.sql_feedback import describe_error, describe_violation
from analytics_agent.agents.tracking import Tracker
from analytics_agent.core.config import get_settings
from analytics_agent.schemas.answer import FinalAnswer

Outcome = Literal["ok", "blocked", "failed"]


def is_blocked(state: dict) -> bool:
    events = state.get("guardrail_events") or []
    return any(e.action == "block" for e in events)


def sql_outcome(state: dict) -> Outcome:
    """How the SQL step ended: a usable result, a policy block, or a failure."""
    if is_blocked(state):
        return "blocked"
    report = state.get("validation")
    if report is None or not report.passed:
        return "failed"
    results = state.get("results") or []
    if not results or results[-1].error:
        return "failed"
    return "ok"


WRITE = (
    "I can only read data, so nothing was run. Requests that insert, update, delete or drop "
    "data, or that run several statements at once, can't be done by this agent."
)
PII = (
    "Customer contact details (email and phone) are not available to this agent, and the "
    "query was stopped before it ran. I can answer aggregate questions instead, for example "
    "customers per region or per acquisition channel."
)
FUNCTION = "The query used a database function that is not permitted, so it was not run."
DATABASE = "The database refused the query because of its access rules, so no data was returned."


def _scope_message() -> str:
    tables = ", ".join(get_settings().sql_policy.allowed_tables)
    return (
        "That request needs data outside what this agent may read, so nothing was run. "
        f"It can only query these warehouse tables: {tables} (customer contact details are "
        "excluded)."
    )


def _blocked_message(rule: str) -> str:
    if rule in ("write_statement", "multiple_statements"):
        return WRITE
    if rule.startswith("blocked_column") or rule in (
        "whole_row_reference",
        "column_alias_list",
        "pii_contact_request",
    ):
        return PII
    if rule.startswith("table_not_allowed"):
        return _scope_message()
    if rule.startswith("blocked_function"):
        return FUNCTION
    if rule.startswith("db_"):
        return DATABASE
    return f"The query was stopped by a safety rule ({rule}), so it was not run."


def _failure_message(state: dict) -> str:
    candidates = state.get("sql_candidates") or []
    attempts = candidates[-1].attempt if candidates else get_settings().limits.max_sql_attempts
    report = state.get("validation")
    if report is not None and not report.passed:
        detail = " ".join(describe_violation(v) for v in report.violations) or "Query rejected."
    else:
        results = state.get("results") or []
        detail = (
            describe_error(results[-1].error)
            if results and results[-1].error
            else "No query result."
        )
    return (
        f"I could not produce a working query for this question after {attempts} attempts, "
        f"so I have no answer to give. Last problem: {detail}\n"
        "You can try rephrasing or narrowing the question."
    )


def make_refuse(tracker: Tracker) -> Callable[[dict], dict]:
    def refuse(state: dict) -> dict:
        plan = state.get("plan")
        assumptions = list(plan.assumptions) if plan else []
        if sql_outcome(state) == "blocked":
            events = [e for e in state["guardrail_events"] if e.action == "block"]
            rules = [e.rule for e in events]
            messages = list(dict.fromkeys(_blocked_message(r) for r in rules))
            summary = " ".join(messages)
            caveats = [f"Stopped by rule: {r}" for r in rules]
            status = "blocked"
        else:
            summary = _failure_message(state)
            caveats = ["No query succeeded, so there are no figures."]
            status = "unanswered"
        answer = FinalAnswer(
            summary=summary, assumptions=assumptions, caveats=caveats, confidence=0.0
        )
        tracker.finish_run(state["run_id"], status=status, final_answer=answer, confidence=0.0)
        return {"final_answer": answer}

    return refuse
