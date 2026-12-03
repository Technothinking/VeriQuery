"""LLM gateway request/response models (Week 1, Day 6). Used from Week 2."""

from __future__ import annotations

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
