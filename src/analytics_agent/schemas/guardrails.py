"""Guardrail event model (Week 1, Day 6).

Not the same class as db.models.GuardrailEvent (the ORM row). This one travels in the
graph state; the persist node converts it to a row.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class GuardrailEvent(BaseModel):
    stage: Literal["input", "sql", "output"]
    rule: str
    action: Literal["block", "redact", "rewrite", "flag"]
    details: dict[str, Any] = Field(default_factory=dict)
