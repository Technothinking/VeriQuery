"""Planner output models (Week 1, Day 6)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SubTask(BaseModel):
    id: str
    goal: str  # e.g. "segment repeat rate by category"
    dimension: str | None = None  # category | channel | cohort | region
    status: Literal["todo", "running", "done", "failed"] = "todo"


class Plan(BaseModel):
    question_type: Literal["simple", "why", "compare", "ambiguous"]
    assumptions: list[str] = Field(default_factory=list)
    subtasks: list[SubTask] = Field(default_factory=list)
