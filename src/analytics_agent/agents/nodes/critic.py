"""Critic node (Week 3, Day 6): sanity checks on the last executed result.

Checks: empty_result, join_fanout, total_mismatch (against a control query), small_sample
and implausible_value. No model calls. A failed check sends a suggestion back to the SQL
generator; small_sample and item counts only add a caveat.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, timedelta

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from analytics_agent.agents.tracking import Tracker
from analytics_agent.core.errors import SQLExecutionError
from analytics_agent.core.ids import new_query_id
from analytics_agent.core.logging import get_logger
from analytics_agent.schemas.answer import CriticVerdict
from analytics_agent.schemas.sql import QueryResult
from analytics_agent.tools import sql_tool

log = get_logger(__name__)

MIN_SAMPLE = 30
RETRY_ONCE = {"empty_result", "implausible_value"}
RATE_NAMES = re.compile(r"rate|share|pct|percent", re.I)
SIZE_NAMES = re.compile(
    r"cohort|sample|_size$|^n$|^(total_)?(customers|orders|items)(_count)?$|^(num|n)_", re.I
)
DATE_TEXT = re.compile(r"\d{4}-\d{2}-\d{2}")

# Columns that get repeated when the base table is joined to a "many" table.
FANOUT = {
    "orders": ({"total_amount", "discount_amount"}, {"order_items"}),
    "marketing_spend": ({"spend", "clicks", "impressions"}, {"customers", "orders"}),
}

# Reconciliation control query (see the order-vs-item revenue analyst note).
CONTROL_SQL = """WITH item_value AS (
  SELECT order_id, SUM(quantity * unit_price) AS iv
  FROM warehouse.order_items GROUP BY order_id
)
SELECT CAST(date_trunc('week', o.order_ts) AS date) AS week,
       ROUND(SUM(v.iv) / NULLIF(SUM(o.total_amount + o.discount_amount), 0), 2) AS ratio
FROM warehouse.orders o
JOIN item_value v ON v.order_id = o.order_id
GROUP BY 1
HAVING SUM(v.iv) > 1.05 * SUM(o.total_amount + o.discount_amount)
ORDER BY 1
LIMIT 200"""


# ---------------------------------------------------------------- result checks
def is_number(value) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def is_rate(column: str) -> bool:
    return bool(RATE_NAMES.search(column))


def is_size(column: str) -> bool:
    return bool(SIZE_NAMES.search(column)) and not is_rate(column)


def is_empty(result: QueryResult) -> bool:
    if not result.rows:
        return True
    return len(result.rows) == 1 and all(v is None or v == 0 for v in result.rows[0])


def implausible_values(result: QueryResult) -> list[str]:
    found = []
    for row in result.rows:
        for column, value in zip(result.columns, row, strict=False):
            name = column.lower()
            if not (is_number(value) and is_rate(name)):
                continue
            if any(word in name for word in ("growth", "change", "margin", "diff")):
                continue
            ratio = value / 100 if value > 1 else value
            if (
                value < 0
                or ratio > 1
                or ("repeat" in name and ratio > 0.8)
                or ("return" in name and ratio > 0.5)
            ):
                found.append(f"{column}={value}")
    return found


def has_small_sample(result: QueryResult) -> bool:
    if not any(is_rate(c) or "aov" in c.lower() or "avg" in c.lower() for c in result.columns):
        return False
    return any(
        is_size(column) and is_number(value) and value < MIN_SAMPLE
        for row in result.rows
        for column, value in zip(result.columns, row, strict=False)
    )


# ---------------------------------------------------------------- SQL checks
def _parse(sql: str):
    try:
        return sqlglot.parse_one(sql, read="postgres")
    except SqlglotError:
        return None


def _direct_tables(select: exp.Select) -> dict[str, str]:
    """alias -> table name for the tables in this SELECT's own FROM and JOINs."""
    sources = []
    from_ = select.args.get("from_") or select.args.get("from")
    if from_ is not None:
        sources.append(from_.this)
    sources += [join.this for join in select.args.get("joins") or []]
    return {t.alias_or_name.lower(): t.name.lower() for t in sources if isinstance(t, exp.Table)}


def _own(select: exp.Select, *types) -> list:
    return [n for n in select.find_all(*types) if n.find_ancestor(exp.Select) is select]


def has_fanout(tree) -> bool:
    for select in tree.find_all(exp.Select):
        tables = _direct_tables(select)
        names = set(tables.values())
        for base, (columns, many) in FANOUT.items():
            if base not in names or not names & many:
                continue
            for agg in _own(select, exp.Sum, exp.Avg):
                if any(c.name.lower() in columns for c in agg.find_all(exp.Column)):
                    return True
        if {"orders", "order_items"} <= names:
            for count in _own(select, exp.Count):
                col = count.this
                if (
                    isinstance(col, exp.Column)
                    and col.name.lower() == "order_id"
                    and tables.get(col.table.lower()) == "orders"
                ):
                    return True
    return False


def item_aggregation(tree) -> str | None:
    """'sum' or 'count' if the query aggregates order_items rows, else None."""
    if not any(t.name.lower() == "order_items" for t in tree.find_all(exp.Table)):
        return None
    uses_values = any(
        c.name.lower() in {"quantity", "unit_price"} for c in tree.find_all(exp.Column)
    )
    if uses_values and any(tree.find_all(exp.Sum, exp.Avg)):  # also through subqueries and CTEs
        return "sum"
    for select in tree.find_all(exp.Select):
        if "order_items" not in _direct_tables(select).values():
            continue
        if any(not isinstance(c.this, exp.Distinct) for c in _own(select, exp.Count)):
            return "count"
    return None


def dedupes_items(tree) -> bool:
    """SELECT DISTINCT over order_items values, which also merges legitimate lines."""
    for select in tree.find_all(exp.Select):
        if not select.args.get("distinct"):
            continue
        if "order_items" not in _direct_tables(select).values():
            continue
        if any(
            c.name.lower() in {"quantity", "unit_price"}
            for projection in select.expressions
            for c in projection.find_all(exp.Column)
        ):
            return True
    return False


def _date_of(node) -> str | None:
    for lit in node.find_all(exp.Literal):
        if lit.is_string and DATE_TEXT.match(lit.this):
            return lit.this[:10]
    return None


def date_bounds(tree) -> tuple[str | None, str | None]:
    """Widest order_ts range the query filters on. None means no bound on that side."""

    def on_order_ts(node) -> bool:
        return any(c.name.lower() == "order_ts" for c in node.find_all(exp.Column))

    lows, highs = [], []
    for node in tree.find_all(exp.GT, exp.GTE, exp.LT, exp.LTE):
        if node.find_ancestor(exp.Case, exp.Filter) or not on_order_ts(node.this):
            continue
        day = _date_of(node.expression)
        if day:
            (lows if isinstance(node, exp.GT | exp.GTE) else highs).append(day)
    for node in tree.find_all(exp.Between):
        if node.find_ancestor(exp.Case, exp.Filter) or not on_order_ts(node.this):
            continue
        low, high = _date_of(node.args["low"]), _date_of(node.args["high"])
        lows += [low] if low else []
        highs += [high] if high else []
    return (min(lows) if lows else None, max(highs) if highs else None)


def affected_weeks(control: QueryResult, sql: str, tree) -> list[str]:
    """Duplicated weeks that the query covers and does not handle explicitly."""
    low, high = date_bounds(tree)
    weeks = []
    for row in control.rows:
        week = str(row[0])[:10]
        if week in sql:  # the query already weights or excludes this week
            continue
        end = (date.fromisoformat(week) + timedelta(days=7)).isoformat()
        if (low is None or low < end) and (high is None or high > week):
            weeks.append(week)
    return weeks


# ---------------------------------------------------------------- node
def make_critic(tracker: Tracker, run_control: Callable | None = None) -> Callable[[dict], dict]:
    def control_query(run_id: str) -> QueryResult | None:
        run = run_control or sql_tool.run_query
        try:
            result = run(CONTROL_SQL, query_id=new_query_id())
        except SQLExecutionError as exc:
            log.warning("critic_control_failed", error=exc.code)
            return None
        tracker.record_query(
            run_id=run_id,
            query_id=result.query_id,
            sql=CONTROL_SQL,
            validated=True,
            validation_report={"kind": "critic_control"},
            row_count=result.row_count,
            exec_ms=result.exec_ms,
            error=result.error,
        )
        return None if result.error else result

    def critic(state: dict) -> dict:
        results = state.get("results") or []
        if not results or results[-1].error:  # the deep path is still a stub
            return {"critic": CriticVerdict(ok=True)}
        result = results[-1]
        sql = state["sql_candidates"][-1].sql
        issues: list[str] = []
        retry: list[str] = []
        notes: list[str] = []

        def flag(issue: str, note: str, *, retryable: bool = True) -> None:
            if issue not in issues:
                issues.append(issue)
            notes.append(note)
            if retryable:
                retry.append(issue)

        if is_empty(result):
            flag(
                "empty_result",
                "The query returned no data. Check filter values, spelling and date ranges "
                "against the data dictionary. If they are right, keep the query unchanged.",
            )
        else:
            bad = implausible_values(result)
            if bad:
                flag(
                    "implausible_value",
                    f"Implausible values ({', '.join(bad[:3])}). Look for NULLs ignored by AVG, "
                    "a wrong denominator or a join that duplicates rows.",
                )
            if has_small_sample(result):
                flag(
                    "small_sample",
                    f"At least one group has fewer than {MIN_SAMPLE} records.",
                    retryable=False,
                )

        tree = _parse(sql)
        if tree is not None and "empty_result" not in issues:
            if has_fanout(tree):
                flag(
                    "join_fanout",
                    "A join repeats rows before they are aggregated. Aggregate the 'many' side "
                    "in a CTE first, or compute the figure from the base table alone.",
                )
            kind = item_aggregation(tree)
            control = control_query(state["run_id"]) if kind else None
            weeks = affected_weeks(control, sql, tree) if control else []
            if weeks:
                start = weeks[0]
                end = (date.fromisoformat(start) + timedelta(days=7)).isoformat()
                flag(
                    "total_mismatch",
                    "Item-level values do not reconcile with orders for the week(s) starting "
                    f"{', '.join(weeks)}: order_items rows are duplicated. Weight those lines by "
                    f"0.5 using CASE on o.order_ts >= '{start}' AND o.order_ts < '{end}'. "
                    "Do not use DISTINCT.",
                    retryable=kind == "sum",
                )
            if dedupes_items(tree):
                flag(
                    "total_mismatch",
                    "Do not use SELECT DISTINCT on order_items: it merges legitimate lines. "
                    "Read the table directly and weight the duplicated week by 0.5.",
                )

        retry_count = state.get("retry_count", 0)
        if retry and set(retry) <= RETRY_ONCE and retry_count >= 1:
            retry = []  # asked once already: accept it and report a caveat
        verdict = CriticVerdict(ok=not retry, issues=issues, suggestion=" ".join(notes) or None)
        if retry:
            return {"critic": verdict, "retry_count": retry_count + 1}
        return {"critic": verdict}

    return critic
