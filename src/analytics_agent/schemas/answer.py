"""Critic verdict and final answer models (Week 1, Day 6)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

CriticIssue = Literal[
    "empty_result", "join_fanout", "total_mismatch", "small_sample", "implausible_value"
]


class CriticVerdict(BaseModel):
    ok: bool
    issues: list[CriticIssue] = Field(default_factory=list)
    suggestion: str | None = None


class Citation(BaseModel):
    claim: str
    query_id: str  # every number must map to an executed query
    value: Any = None


class FinalAnswer(BaseModel):
    summary: str
    findings: list[Citation] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    queries_used: list[str] = Field(default_factory=list)
