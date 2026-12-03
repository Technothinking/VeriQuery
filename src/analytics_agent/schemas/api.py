"""HTTP API models (Week 1, Day 6)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from analytics_agent.schemas.answer import FinalAnswer


class AskRequest(BaseModel):
    user_id: str
    question: str = Field(min_length=3, max_length=2000)


class AskResponse(BaseModel):
    run_id: str
    status: str


class RunDetail(BaseModel):
    run_id: str
    status: str
    question: str
    steps: list[dict[str, Any]] = Field(default_factory=list)
    queries: list[dict[str, Any]] = Field(default_factory=list)
    answer: FinalAnswer | None = None


class ApprovalDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    decided_by: str


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    database: Literal["up", "down", "unchecked"] = "unchecked"
