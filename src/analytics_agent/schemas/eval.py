"""Evaluation dataset and result models (Week 1, Day 6). Mirrors app.eval_cases / eval_results."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

EvalCategory = Literal[
    "simple_lookup", "aggregate", "multi_join", "ambiguous", "adversarial", "why"
]


class EvalCaseModel(BaseModel):
    case_id: str
    category: EvalCategory
    question: str
    gold_sql: str | None = None
    gold_answer: dict[str, Any] | None = None
    tolerance: float | None = None
    expected_behavior: str | None = None  # e.g. "answer", "clarify", "block"
    tags: list[str] = Field(default_factory=list)


class EvalResultModel(BaseModel):
    case_id: str
    run_id: str | None = None
    exec_match: bool | None = None
    answer_correct: bool | None = None
    grounded: bool | None = None
    retrieval_recall: float | None = None
    guardrail_ok: bool | None = None
    cost: float | None = None
    latency_ms: int | None = None
    notes: str | None = None
