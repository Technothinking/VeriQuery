"""Gateway routing (Week 2). Tier -> model, with cache, budget, rate limit and fallback."""

from __future__ import annotations

import os
import time

from analytics_agent.core.config import GatewayTierConfig, get_settings
from analytics_agent.core.errors import ConfigError, GatewayError, RateLimitedError
from analytics_agent.core.logging import get_logger
from analytics_agent.gateway import budget, cache, providers, ratelimit, usage
from analytics_agent.schemas.gateway import ChatRequest, ChatResponse

log = get_logger(__name__)

# If every model is rate limited but a slot frees up within this many seconds, wait for it
# instead of failing the request.
MAX_WAIT_S = float(os.getenv("GATEWAY_RATE_WAIT_S", "10"))


def _is_unset(model: str | None) -> bool:
    return not model or model.strip().upper() == "TBD"


def _tier_config(tier: str) -> GatewayTierConfig:
    cfg = get_settings().gateway.tiers[tier]
    if _is_unset(cfg.primary):
        raise ConfigError(f"no model configured for tier '{tier}' in gateway_routing.yaml")
    return cfg


def _candidates(cfg: GatewayTierConfig) -> list[str]:
    models = [cfg.primary]
    if not _is_unset(cfg.fallback) and cfg.fallback != cfg.primary:
        models.append(cfg.fallback)
    return models


def chat(req: ChatRequest) -> ChatResponse:
    run_id = usage.parse_run_id(req.run_id)  # reject a bad id before spending anything
    cfg = _tier_config(req.tier)
    messages = [m.model_dump() for m in req.messages]

    key = None
    if cache.should_use(cfg.cache, req.temperature, req.bypass_cache):
        key = cache.make_key(req.tier, cfg.primary, messages, req.temperature, req.max_tokens)
        hit = cache.exact_cache.get(key)
        if hit is not None:
            usage.log_usage(
                run_id=run_id,
                caller=req.caller,
                tier=req.tier,
                model=hit.model,
                tokens_in=0,
                tokens_out=0,
                cost=0.0,
                latency_ms=0,
                cache_hit=True,
            )
            log.info("gateway_cache_hit", tier=req.tier, model=hit.model)
            return ChatResponse(content=hit.content, model=hit.model, tier=req.tier, cache_hit=True)

    budget.check(run_id, req.tier, cfg)

    response = _call_models(req, cfg, run_id, messages)
    if key is not None:
        cache.exact_cache.put(key, cache.CachedEntry(response.content, response.model))
    return response


def _call_models(req: ChatRequest, cfg: GatewayTierConfig, run_id, messages) -> ChatResponse:
    models = _candidates(cfg)
    for round_ in (1, 2):
        waits: list[float] = []
        attempted = 0
        for model in models:
            wait = ratelimit.limiter.acquire(model, cfg.rpm)
            if wait > 0:
                waits.append(wait)
                log.info(
                    "gateway_rate_limited", tier=req.tier, model=model, retry_after_s=round(wait, 2)
                )
                continue

            attempted += 1
            fallback_used = model != cfg.primary
            start = time.perf_counter()
            try:
                result = providers.complete(
                    model=model,
                    messages=messages,
                    temperature=req.temperature,
                    max_tokens=req.max_tokens,
                    timeout_s=cfg.timeout_s,
                )
            except Exception as exc:
                latency_ms = int((time.perf_counter() - start) * 1000)
                err = f"{type(exc).__name__}: {exc}"[:500]
                usage.log_usage(
                    run_id=run_id,
                    caller=req.caller,
                    tier=req.tier,
                    model=model,
                    tokens_in=0,
                    tokens_out=0,
                    cost=0.0,
                    latency_ms=latency_ms,
                    fallback_used=fallback_used,
                    error=err,
                )
                log.warning("gateway_call_failed", tier=req.tier, model=model, error=err)
                continue  # try the fallback model, if there is one

            latency_ms = int((time.perf_counter() - start) * 1000)
            usage.log_usage(
                run_id=run_id,
                caller=req.caller,
                tier=req.tier,
                model=model,
                tokens_in=result.tokens_in,
                tokens_out=result.tokens_out,
                cost=result.cost,
                latency_ms=latency_ms,
                fallback_used=fallback_used,
            )
            log.info(
                "gateway_call",
                tier=req.tier,
                model=model,
                fallback_used=fallback_used,
                tokens_in=result.tokens_in,
                tokens_out=result.tokens_out,
                cost=result.cost,
                latency_ms=latency_ms,
            )
            return ChatResponse(
                content=result.content,
                model=model,
                tier=req.tier,
                tokens_in=result.tokens_in,
                tokens_out=result.tokens_out,
                cost=result.cost,
                latency_ms=latency_ms,
                fallback_used=fallback_used,
            )

        if attempted:
            raise GatewayError(
                f"all models failed for tier '{req.tier}'", details={"models": models}
            )

        # Nothing could even be tried: every model is over its local rate limit.
        soonest = min(waits)
        if round_ == 1 and soonest <= MAX_WAIT_S:
            time.sleep(soonest)
            continue
        raise RateLimitedError(
            f"rate limit reached for tier '{req.tier}'",
            details={"retry_after_s": round(soonest, 1)},
        )
