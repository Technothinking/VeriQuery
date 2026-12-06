"""LiteLLM provider adapter (Week 2, Day 1).

The only module that talks to an LLM provider. Everything else in the project goes through
the gateway. LiteLLM is imported lazily so unit tests can run without it.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from dotenv import load_dotenv

load_dotenv()  # provider keys (GEMINI_API_KEY, ...) live in .env and are read by LiteLLM

TIMEOUT_S = float(os.getenv("GATEWAY_TIMEOUT_S", "60"))


@dataclass(frozen=True)
class ProviderResult:
    content: str
    tokens_in: int
    tokens_out: int
    cost: float


def complete(
    model: str,
    messages: list[dict[str, str]],
    temperature: float = 0.0,
    max_tokens: int | None = None,
    timeout_s: float | None = None,
) -> ProviderResult:
    import litellm

    litellm.suppress_debug_info = True

    kwargs: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "timeout": timeout_s or TIMEOUT_S,
        "num_retries": 0,  # retries and fallback are the gateway's job (Day 2)
    }
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens

    resp = litellm.completion(**kwargs)

    content = resp.choices[0].message.content or ""
    usage = getattr(resp, "usage", None)
    tokens_in = int(getattr(usage, "prompt_tokens", 0) or 0)
    tokens_out = int(getattr(usage, "completion_tokens", 0) or 0)
    try:
        cost = float(litellm.completion_cost(completion_response=resp) or 0.0)
    except Exception:  # model missing from LiteLLM's price table
        cost = 0.0
    return ProviderResult(content=content, tokens_in=tokens_in, tokens_out=tokens_out, cost=cost)


@dataclass(frozen=True)
class EmbedResult:
    vectors: list[list[float]]
    tokens_in: int
    cost: float


def embed(
    model: str,
    texts: list[str],
    dimensions: int | None = None,
    timeout_s: float | None = None,
) -> EmbedResult:
    import litellm

    litellm.suppress_debug_info = True

    kwargs: dict[str, Any] = {
        "model": model,
        "input": texts,
        "timeout": timeout_s or TIMEOUT_S,
        "num_retries": 0,  # retries are the caller's job
    }
    if dimensions:
        kwargs["dimensions"] = dimensions

    resp = litellm.embedding(**kwargs)

    items = sorted(
        resp.data,
        key=lambda d: (d["index"] if isinstance(d, dict) else getattr(d, "index", 0)) or 0,
    )
    vectors = [
        [float(x) for x in (d["embedding"] if isinstance(d, dict) else d.embedding)] for d in items
    ]
    usage = getattr(resp, "usage", None)
    tokens_in = int(getattr(usage, "prompt_tokens", 0) or 0)
    try:
        cost = float(litellm.completion_cost(completion_response=resp) or 0.0)
    except Exception:  # model missing from LiteLLM's price table
        cost = 0.0
    return EmbedResult(vectors=vectors, tokens_in=tokens_in, cost=cost)
