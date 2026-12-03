"""SQL generation, validation and execution models (Week 1, Day 6)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class SQLCandidate(BaseModel):
    sql: str
    rationale: str
    tables_used: list[str] = Field(default_factory=list)
    attempt: int = 1


class ValidationReport(BaseModel):
    passed: bool
    violations: list[str] = Field(default_factory=list)  # e.g. "blocked_column:email"
    estimated_cost: float | None = None
    needs_approval: bool = False


class QueryResult(BaseModel):
    query_id: str
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)  # truncated to the row cap
    row_count: int = 0
    exec_ms: int = 0
    error: str | None = None
