"""Embeddings through the gateway (Week 2, Day 5).

Same rules as chat: usage rows in app.gateway_usage (tier "embed"), local rate limit,
no direct provider access from anywhere else. Long inputs are split into provider batches.
"""

from __future__ import annotations

import os
import time

from analytics_agent.core.config import get_settings
from analytics_agent.core.errors import ConfigError, GatewayError, RateLimitedError
from analytics_agent.core.logging import get_logger
from analytics_agent.gateway import providers, ratelimit, usage
from analytics_agent.schemas.gateway import EmbedRequest, EmbedResponse

log = get_logger(__name__)

TIER = "embed"
MAX_WAIT_S = float(os.getenv("GATEWAY_RATE_WAIT_S", "10"))
TIMEOUT_S = float(os.getenv("GATEWAY_EMBED_TIMEOUT_S", "60"))


def _take_slot(model: str, rpm: int | None) -> None:
    for _ in range(3):
        wait = ratelimit.limiter.acquire(f"embed:{model}", rpm)
        if wait <= 0:
            return
        if wait > MAX_WAIT_S:
            raise RateLimitedError(
                "rate limit reached for embeddings", details={"retry_after_s": round(wait, 1)}
            )
        time.sleep(wait)
    raise RateLimitedError("rate limit reached for embeddings", details={"retry_after_s": 1.0})


def embed(req: EmbedRequest) -> EmbedResponse:
    run_id = usage.parse_run_id(req.run_id)
    cfg = get_settings().embedding
    model = (cfg.model or "").strip()
    if not model or model.upper() == "TBD":
        raise ConfigError("no embedding model configured in settings.yaml")

    vectors: list[list[float]] = []
    tokens = 0
    cost = 0.0
    started = time.perf_counter()

    for i in range(0, len(req.texts), cfg.batch_size):
        batch = req.texts[i : i + cfg.batch_size]
        _take_slot(model, cfg.rpm)
        t0 = time.perf_counter()
        try:
            result = providers.embed(
                model=model,
                texts=batch,
                dimensions=cfg.dim if cfg.send_dimensions else None,
                timeout_s=TIMEOUT_S,
            )
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"[:500]
            usage.log_usage(
                run_id=run_id, caller=req.caller, tier=TIER, model=model,
                tokens_in=0, tokens_out=0, cost=0.0,
                latency_ms=int((time.perf_counter() - t0) * 1000), error=err,
            )  # fmt: skip
            log.warning("gateway_embed_failed", model=model, error=err)
            raise GatewayError("embedding call failed", details={"model": model}) from exc

        bad = [len(v) for v in result.vectors if len(v) != cfg.dim]
        if len(result.vectors) != len(batch) or bad:
            err = f"expected {len(batch)} vectors of {cfg.dim} dims, got {len(result.vectors)} / {sorted(set(bad))}"
            usage.log_usage(
                run_id=run_id, caller=req.caller, tier=TIER, model=model,
                tokens_in=result.tokens_in, tokens_out=0, cost=result.cost,
                latency_ms=int((time.perf_counter() - t0) * 1000), error=err,
            )  # fmt: skip
            raise GatewayError(
                "embedding model returned unexpected shape",
                details={"expected_dim": cfg.dim, "hint": "check embedding.dim / send_dimensions"},
            )

        usage.log_usage(
            run_id=run_id, caller=req.caller, tier=TIER, model=model,
            tokens_in=result.tokens_in, tokens_out=0, cost=result.cost,
            latency_ms=int((time.perf_counter() - t0) * 1000),
        )  # fmt: skip
        vectors.extend(result.vectors)
        tokens += result.tokens_in
        cost += result.cost

    return EmbedResponse(
        embeddings=vectors,
        model=model,
        dim=cfg.dim,
        tokens_in=tokens,
        cost=cost,
        latency_ms=int((time.perf_counter() - started) * 1000),
    )
