"""Synthesizer v1 (Week 3, Day 6): a FinalAnswer whose numbers all come from the result.

The model (`strong` tier) writes text with cell placeholders and code fills in the values.
If the text cannot be verified, a code-written summary is used instead.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

import sqlglot
from pydantic import BaseModel, Field
from sqlglot import exp
from sqlglot.errors import SqlglotError

from analytics_agent.agents.llm import ask_json, load_prompt
from analytics_agent.agents.nodes.critic import is_number, is_rate, is_size
from analytics_agent.core.errors import AgentError
from analytics_agent.core.logging import get_logger
from analytics_agent.gateway.client import GatewayClient
from analytics_agent.schemas.answer import Citation, FinalAnswer
from analytics_agent.schemas.sql import QueryResult

log = get_logger(__name__)

MAX_ROWS = 20
PLACEHOLDER = re.compile(r"\[(c\d+)\]")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")

CAVEATS = {
    "empty_result": "The query found no matching data.",
    "join_fanout": "A join may have repeated rows, so totals may be too high.",
    "total_mismatch": "Item-level figures include a week with duplicated order_items rows.",
    "small_sample": "Some groups are small, so their figures are unstable.",
    "implausible_value": "A value is outside the expected range; check it before relying on it.",
}
PENALTY = {
    "empty_result": 0.4,
    "join_fanout": 0.4,
    "total_mismatch": 0.3,
    "small_sample": 0.2,
    "implausible_value": 0.3,
}


class SummaryReply(BaseModel):
    summary: str = Field(min_length=1)


@dataclass
class Cell:
    ref: str
    row: int
    column: str
    value: float
    text: str


def format_value(column: str, value) -> str:
    if value is None:
        return "no value"
    if not is_number(value):
        return str(value)
    if "year" in column.lower():
        return str(int(value))
    if is_rate(column) and 0 <= value <= 1:
        return f"{value * 100:.2f}%"
    if float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,.2f}" if abs(value) >= 1 else f"{value:.4f}"


def _is_label(column: str, value) -> bool:
    return not is_number(value) or "year" in column.lower() or "month" in column.lower()


def row_label(columns: list[str], row: list) -> str:
    return ", ".join(f"{c}={v}" for c, v in zip(columns, row, strict=False) if _is_label(c, v))


def build_cells(result: QueryResult) -> list[Cell]:
    cells: list[Cell] = []
    for i, row in enumerate(result.rows[:MAX_ROWS]):
        for column, value in zip(result.columns, row, strict=False):
            if is_number(value):
                ref = f"c{len(cells) + 1}"
                cells.append(Cell(ref, i, column, value, format_value(column, value)))
    return cells


def fallback_summary(result: QueryResult) -> str:
    lines = []
    for row in result.rows[:MAX_ROWS]:
        lines.append(
            ", ".join(
                f"{c}: {format_value(c, v)}" for c, v in zip(result.columns, row, strict=False)
            )
        )
    return "\n".join(lines) + "."


def render(template: str, cells: list[Cell], allowed_text: str) -> str | None:
    """Fill the placeholders, or None if the text cannot be verified."""
    by_ref = {c.ref: c for c in cells}
    refs = set(PLACEHOLDER.findall(template))
    if not refs <= set(by_ref) or (cells and not refs):
        return None
    allowed = set(NUMBER.findall(allowed_text))
    if any(n not in allowed for n in NUMBER.findall(PLACEHOLDER.sub(" ", template))):
        return None
    rate_rows = {by_ref[r].row for r in refs if is_rate(by_ref[r].column)}
    if any(c.row in rate_rows and is_size(c.column) and c.ref not in refs for c in cells):
        return None  # a rate without its sample size
    return PLACEHOLDER.sub(lambda m: by_ref[m.group(1)].text, template).replace("%%", "%")


def status_note(sql: str) -> str | None:
    """The order status filter, read from the SQL itself."""
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except SqlglotError:
        return None
    if not any(t.name.lower() in ("orders", "order_items") for t in tree.find_all(exp.Table)):
        return None
    filters, inside = [], False
    for column in tree.find_all(exp.Column):
        if column.name.lower() != "status":
            continue
        condition = column.find_ancestor(exp.EQ, exp.NEQ, exp.In)
        if condition is None:
            continue
        if column.find_ancestor(exp.Case, exp.Filter):
            inside = True
            continue
        if isinstance(condition.parent, exp.Not):
            condition = condition.parent
        text = re.sub(
            r"\b\w+\.status\b", "status", condition.sql(dialect="postgres", comments=False)
        )
        filters.append(text)
    if filters:
        return f"Order status filter: {'; '.join(dict.fromkeys(filters))}."
    if inside:
        return "Order status is used inside the calculation; see the SQL."
    return "No order status filter: orders of all statuses are included."


def confidence_for(issues: list[str], attempts: int, used_fallback: bool) -> float:
    score = 0.9 - 0.1 * max(attempts - 1, 0) - sum(PENALTY.get(i, 0.2) for i in set(issues))
    if used_fallback:
        score -= 0.1
    return round(min(max(score, 0.05), 0.95), 2)


def make_synthesizer(client: GatewayClient) -> Callable[[dict], dict]:
    def write_summary(state: dict, cells: list[Cell], columns, rows, caveats) -> str | None:
        listing = "\n".join(
            f"[{c.ref}] {c.column} ({row_label(columns, rows[c.row]) or 'total'}) = {c.text}"
            for c in cells
        )
        user = (
            f"Question: {state['clean_question']}\n\n"
            f"Caveats: {' '.join(caveats) or '(none)'}\n\nCells:\n{listing}"
        )
        try:
            reply = ask_json(
                client,
                SummaryReply,
                system=load_prompt("synthesizer"),
                user=user,
                tier="strong",
                caller="synthesizer",
                run_id=state["run_id"],
            )
        except AgentError as exc:
            log.warning("synthesizer_llm_failed", error=exc.code)
            return None
        return reply.summary.strip() if reply else None

    def synthesizer(state: dict) -> dict:
        plan = state.get("plan")
        assumptions = list(plan.assumptions) if plan else []
        results = state.get("results") or []
        if not results or results[-1].error:
            answer = FinalAnswer(
                summary="Questions that ask why need the deep analysis path, "
                "which is not built yet, so no analysis was run.",
                assumptions=assumptions,
                confidence=0.0,
            )
            return {"final_answer": answer}

        result = results[-1]
        sql = state["sql_candidates"][-1].sql
        verdict = state.get("critic")
        issues = list(verdict.issues) if verdict else []
        caveats = [CAVEATS[i] for i in issues]
        if len(result.rows) > MAX_ROWS:
            caveats.append(f"Only the first {MAX_ROWS} of {len(result.rows)} rows are summarised.")

        cells = build_cells(result)
        used_fallback = False
        if not result.rows or all(v is None for row in result.rows for v in row):
            summary = "The query returned no data for this question."
        else:
            template = write_summary(state, cells, result.columns, result.rows, caveats)
            strings = [str(v) for row in result.rows for v in row if not is_number(v)]
            allowed = " ".join(
                [
                    state["clean_question"],
                    *assumptions,
                    re.sub(r"(?i)\blimit\s+\d+", "", sql),
                    *strings,
                ]
            )
            summary = render(template, cells, allowed) if template else None
            if summary is None:
                used_fallback = True
                summary = fallback_summary(result)
                caveats.append(
                    "The summary was written by code because the model's wording was "
                    "unavailable or could not be verified."
                )

        note = status_note(sql)
        if note:
            summary = f"{summary}\n{note}"
        findings = []
        for cell in cells:
            label = row_label(result.columns, result.rows[cell.row])
            claim = f"{cell.column} ({label})" if label else cell.column
            findings.append(Citation(claim=claim, query_id=result.query_id, value=cell.value))
        answer = FinalAnswer(
            summary=summary,
            findings=findings,
            assumptions=assumptions,
            caveats=caveats,
            confidence=confidence_for(issues, len(state["sql_candidates"]), used_fallback),
            queries_used=[result.query_id],
        )
        return {"final_answer": answer}

    return synthesizer
