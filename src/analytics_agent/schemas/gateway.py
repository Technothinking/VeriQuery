"""LLM gateway request/response models (Week 1 Day 6; usage models added Week 2 Day 1)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Tier = Literal["fast", "strong", "judge"]


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    tier: Tier
    messages: list[ChatMessage] = Field(min_length=1)
    run_id: str | None = None
    caller: str | None = None  # node name, for usage logs
    temperature: float = 0.0
    max_tokens: int | None = None
    bypass_cache: bool = False  # skip the exact-match cache (used by ablations)


class ChatResponse(BaseModel):
    content: str
    model: str
    tier: Tier
    tokens_in: int = 0
    tokens_out: int = 0
    cost: float = 0.0
    latency_ms: int = 0
    cache_hit: bool = False
    fallback_used: bool = False


class UsageRow(BaseModel):
    id: int
    ts: datetime
    run_id: str | None = None
    caller: str | None = None
    task_tier: str | None = None
    model: str | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost: float | None = None
    latency_ms: int | None = None
    cache_hit: bool = False
    fallback_used: bool = False
    error: str | None = None


class UsageTotals(BaseModel):
    calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cost: float = 0.0
    avg_latency_ms: float = 0.0
    errors: int = 0


class UsageResponse(BaseModel):
    totals: UsageTotals
    by_tier: dict[str, UsageTotals] = Field(default_factory=dict)
    recent: list[UsageRow] = Field(default_factory=list)
