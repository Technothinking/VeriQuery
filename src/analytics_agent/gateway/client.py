"""HTTP client for the LLM gateway (Week 2, Day 4).

Every in-project LLM call goes through this client, never to a provider directly.
Handles the free-tier realities: waits on 429 rate_limited, backs off on 502, retries an empty
answer once with the gateway cache bypassed. Raises AgentError subclasses after that.
"""

from __future__ import annotations

import time

import httpx

from analytics_agent.core.config import get_settings
from analytics_agent.core.errors import (
    BudgetExceededError,
    ConfigError,
    GatewayError,
    InputRejected,
)
from analytics_agent.core.logging import get_logger
from analytics_agent.schemas.gateway import ChatResponse, EmbedResponse

log = get_logger(__name__)


def _error_of(resp: httpx.Response) -> dict:
    try:
        err = resp.json().get("error")
    except ValueError:
        return {}
    return err if isinstance(err, dict) else {}


class GatewayClient:
    def __init__(
        self,
        base_url: str | None = None,
        *,
        client: httpx.Client | None = None,
        max_retries: int = 4,
        timeout_s: float = 150.0,
    ):
        self.base_url = (base_url or get_settings().env.gateway_url).rstrip("/")
        self.url = f"{self.base_url}/gateway/v1/chat"
        self.embed_url = f"{self.base_url}/gateway/v1/embeddings"
        self.max_retries = max_retries
        self.client = client or httpx.Client(timeout=timeout_s)

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        tier: str = "fast",
        caller: str | None = None,
        run_id: str | None = None,
        temperature: float = 0.0,
        max_tokens: int | None = None,
        bypass_cache: bool = False,
    ) -> ChatResponse:
        last_error = "unknown"
        for attempt in range(1, self.max_retries + 1):
            body = {
                "tier": tier,
                "messages": messages,
                "caller": caller,
                "run_id": run_id,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "bypass_cache": bypass_cache,
            }
            body = {k: v for k, v in body.items() if v is not None}
            try:
                resp = self.client.post(self.url, json=body)
            except httpx.HTTPError as exc:
                last_error = type(exc).__name__
                log.warning("gateway_client_http_error", error=last_error, attempt=attempt)
                time.sleep(min(5 * attempt, 20))
                continue

            if resp.status_code == 200:
                data = ChatResponse(**resp.json())
                if data.content.strip():
                    return data
                bypass_cache = True  # an empty answer may be cached by the gateway
                last_error = "empty response"
                continue

            err = _error_of(resp)
            code = err.get("code")
            last_error = f"{resp.status_code} {code or ''}".strip()
            if resp.status_code == 429 and code == "rate_limited":
                wait = float(err.get("details", {}).get("retry_after_s", 5)) + 0.5
                time.sleep(wait)
                continue
            message = err.get("message", "")
            details = err.get("details") or {}
            if code == "budget_exceeded":
                raise BudgetExceededError(message, details=details)
            if code == "config_error":
                raise ConfigError(message, details=details)
            if code == "input_rejected":
                raise InputRejected(message, details=details)
            time.sleep(min(5 * attempt, 20))  # 502 and anything else: back off, retry
        raise GatewayError(f"gateway call failed after {self.max_retries} attempts: {last_error}")

    def embed(
        self, texts: list[str], *, caller: str | None = None, run_id: str | None = None
    ) -> EmbedResponse:
        last_error = "unknown"
        for attempt in range(1, self.max_retries + 1):
            body = {"texts": texts, "caller": caller, "run_id": run_id}
            body = {k: v for k, v in body.items() if v is not None}
            try:
                resp = self.client.post(self.embed_url, json=body)
            except httpx.HTTPError as exc:
                last_error = type(exc).__name__
                log.warning("gateway_client_http_error", error=last_error, attempt=attempt)
                time.sleep(min(5 * attempt, 20))
                continue

            if resp.status_code == 200:
                return EmbedResponse(**resp.json())

            err = _error_of(resp)
            code = err.get("code")
            last_error = f"{resp.status_code} {code or ''}".strip()
            if resp.status_code == 429 and code == "rate_limited":
                time.sleep(float(err.get("details", {}).get("retry_after_s", 5)) + 0.5)
                continue
            message = err.get("message", "")
            details = err.get("details") or {}
            if code == "config_error":
                raise ConfigError(message, details=details)
            if code == "input_rejected" or resp.status_code == 422:
                raise InputRejected(message or "invalid embedding request", details=details)
            time.sleep(min(5 * attempt, 20))
        raise GatewayError(f"embedding call failed after {self.max_retries} attempts: {last_error}")
