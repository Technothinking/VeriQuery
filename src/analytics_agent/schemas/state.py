"""LangGraph state (Week 1, Day 6).

No `from __future__ import annotations` here on purpose: LangGraph reads the Annotated
reducers from the real type hints.
"""

from operator import add
from typing import Annotated, Literal, TypedDict

from analytics_agent.schemas.answer import CriticVerdict, FinalAnswer
from analytics_agent.schemas.guardrails import GuardrailEvent
from analytics_agent.schemas.plan import Plan
from analytics_agent.schemas.sql import QueryResult, SQLCandidate, ValidationReport


class AgentState(TypedDict):
    run_id: str
    user_id: str
    question: str
    clean_question: str
    needs_clarification: bool
    clarifying_question: str | None
    retrieved_context: list[dict]  # tree + vector hits with provenance
    plan: Plan | None
    sql_candidates: Annotated[list[SQLCandidate], add]
    validation: ValidationReport | None
    results: Annotated[list[QueryResult], add]
    critic: CriticVerdict | None
    findings: Annotated[list[dict], add]  # sub-agent outputs
    approval_required: bool
    approval_status: Literal["none", "pending", "approved", "rejected"]
    guardrail_events: Annotated[list[GuardrailEvent], add]
    retry_count: int
    final_answer: FinalAnswer | None
    cost_so_far: float
