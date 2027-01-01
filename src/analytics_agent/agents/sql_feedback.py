"""Turns validator violations and database errors into feedback for the SQL generator
(Week 3, Day 5). Pure functions, no model and no database."""

from __future__ import annotations

from functools import lru_cache

import yaml

from analytics_agent.agents.llm import KNOWLEDGE_DIR, load_prompt
from analytics_agent.core.config import get_settings


@lru_cache
def allowed_customer_columns() -> str:
    path = KNOWLEDGE_DIR / "data_dictionary" / "customers.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    cols = [c["name"] for t in data["tables"] for c in t["columns"] if not c.get("blocked")]
    return ", ".join(cols)


ERROR_HINTS = {
    "57014": (
        "The query ran too long and was cancelled. Filter by date early, aggregate before "
        "joining, and do not join order_items to itself or to returns before aggregating."
    ),
    "42703": "A column name is wrong. Use the exact column names from the retrieved context.",
    "42P01": "A table name is wrong. Use schema-qualified names of the allowed tables.",
    "42883": "A function or operator does not accept those types. Add an explicit cast.",
    "42803": "Every selected column must be in GROUP BY or inside an aggregate.",
    "22012": "Division by zero. Wrap the divisor in NULLIF(divisor, 0).",
    "22P02": "A value has the wrong format for its type. Check literals and casts.",
    "42804": "A type mismatch. Add an explicit cast.",
}


def describe_violation(violation: str) -> str:
    kind, _, arg = violation.partition(":")
    policy = get_settings().sql_policy
    if kind == "parse_error":
        return "The SQL could not be parsed as a PostgreSQL SELECT statement. Check the syntax."
    if kind == "missing_limit":
        return f"The outermost query has no LIMIT. Add LIMIT {policy.default_limit} or smaller."
    if kind == "invalid_limit":
        return "LIMIT must be a plain integer, for example LIMIT 100."
    if kind == "limit_too_high":
        return f"LIMIT is too high. Use LIMIT {policy.default_limit} or smaller."
    if kind in ("cross_join", "natural_join"):
        return (
            "Cross joins, comma joins, NATURAL JOIN and joins without a condition on columns "
            "are not allowed. Join with ON a.col = b.col, or combine single-row results with "
            "scalar subqueries."
        )
    if kind == "select_star":
        return (
            "SELECT * over customers is not allowed. List only these columns: "
            f"{allowed_customer_columns()}."
        )
    if kind == "table_function":
        return (
            "Table functions in FROM (such as generate_series) are not allowed. Use only the "
            "warehouse tables, CTEs and subqueries."
        )
    if kind == "table_not_allowed":
        tables = ", ".join(f"warehouse.{t}" for t in policy.allowed_tables)
        return f"The table {arg} does not exist or is not allowed. Use only: {tables}."
    if kind == "explain_error":
        return f"The database rejected the query when planning it: {arg}"
    return f"The validator rejected the query: {violation}"


def describe_error(error: str) -> str:
    """`error` is a QueryResult.error: "<sqlstate> <message>"."""
    code, _, message = error.partition(" ")
    text = f"The database returned an error ({code}): {message}"
    hint = ERROR_HINTS.get(code)
    return f"{text}\n{hint}" if hint else text


def _execution_problem(state: dict) -> str:
    """The validator or database problem of the previous attempt, or ''."""
    report = state.get("validation")
    if report is not None and not report.passed:
        lines = [f"- {describe_violation(v)}" for v in report.violations]
        return "\n".join(lines) or "- The validator rejected the query."
    results = state.get("results") or []
    if not results or not results[-1].error:
        return ""
    return describe_error(results[-1].error)


def retry_section(state: dict) -> str:
    """Text appended to the generator prompt on a validator, database or critic retry."""
    candidates = state.get("sql_candidates") or []
    if not candidates:
        return ""
    attempt = state.get("sql_attempt", 0)
    problems = []
    verdict = state.get("critic")
    if verdict is not None and not verdict.ok:
        problems.append(f"A sanity check on the result failed: {verdict.suggestion}")
    if attempt >= 1:
        problem = _execution_problem(state)
        if problem:
            problems.append(problem)
    if not problems:
        return ""
    return (
        load_prompt("sql_retry")
        .replace("{n}", str(attempt or len(candidates)))
        .replace("{sql}", candidates[-1].sql)
        .replace("{problem}", "\n".join(problems))
    )
