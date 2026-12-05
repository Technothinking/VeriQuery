import sys
import types
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from analytics_agent.core.config import get_settings
from analytics_agent.gateway import providers, router, usage
from analytics_agent.gateway.app import create_gateway_app
from analytics_agent.gateway.providers import ProviderResult
from analytics_agent.schemas.gateway import UsageResponse, UsageTotals

pytestmark = pytest.mark.week2

BODY = {"tier": "fast", "messages": [{"role": "user", "content": "hi"}], "caller": "test"}


@pytest.fixture
def logged(monkeypatch):
    calls: list[dict] = []
    monkeypatch.setattr(usage, "log_usage", lambda **kw: calls.append(kw) or 1)
    return calls


@pytest.fixture
def client():
    return TestClient(create_gateway_app())


def test_models_are_configured_not_tbd():
    for name, tier in get_settings().gateway.tiers.items():
        assert tier.primary.upper() != "TBD", name
        assert tier.fallback.upper() != "TBD", name


def test_chat_success_logs_usage(monkeypatch, logged, client):
    monkeypatch.setattr(providers, "complete", lambda **kw: ProviderResult("hello", 11, 3, 0.0002))
    r = client.post("/gateway/v1/chat", json=BODY)
    assert r.status_code == 200
    data = r.json()
    assert data["content"] == "hello"
    assert (data["tokens_in"], data["tokens_out"], data["cost"]) == (11, 3, 0.0002)
    assert data["model"] == get_settings().gateway.tiers["fast"].primary
    assert data["tier"] == "fast" and data["cache_hit"] is False
    assert len(logged) == 1
    assert logged[0]["tier"] == "fast" and logged[0]["caller"] == "test"
    assert logged[0].get("error") is None and logged[0]["tokens_in"] == 11


def test_provider_failure_returns_502_and_logs_error(monkeypatch, logged, client):
    def boom(**kw):
        raise RuntimeError("provider down")

    monkeypatch.setattr(providers, "complete", boom)
    r = client.post("/gateway/v1/chat", json=BODY)
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "gateway_error"
    assert len(logged) == 2  # primary and fallback were both tried
    assert all("provider down" in row["error"] for row in logged)
    assert logged[0]["tokens_in"] == 0 and logged[0]["cost"] == 0.0


def test_unconfigured_model_is_a_config_error(monkeypatch, logged, client):
    fake = SimpleNamespace(
        gateway=SimpleNamespace(tiers={"fast": SimpleNamespace(primary="TBD", fallback="x")})
    )
    monkeypatch.setattr(router, "get_settings", lambda: fake)
    r = client.post("/gateway/v1/chat", json=BODY)
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "config_error"


def test_invalid_run_id_rejected_before_calling_provider(monkeypatch, logged, client):
    def must_not_run(**kw):
        raise AssertionError("provider should not be called")

    monkeypatch.setattr(providers, "complete", must_not_run)
    r = client.post("/gateway/v1/chat", json={**BODY, "run_id": "not-a-uuid"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "input_rejected"
    assert logged == []


def test_invalid_tier_is_rejected_by_validation(client):
    r = client.post("/gateway/v1/chat", json={**BODY, "tier": "cheap"})
    assert r.status_code == 422


def test_usage_route_and_limit_validation(monkeypatch, client):
    monkeypatch.setattr(
        usage, "get_usage", lambda run_id=None, limit=50: UsageResponse(totals=UsageTotals())
    )
    assert client.get("/gateway/v1/usage").json()["totals"]["calls"] == 0
    assert client.get("/gateway/v1/usage?limit=0").status_code == 422


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def _fake_litellm(monkeypatch, cost_fails=False):
    seen: dict = {}

    def completion(**kw):
        seen.update(kw)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="hi there"))],
            usage=SimpleNamespace(prompt_tokens=7, completion_tokens=2),
        )

    def completion_cost(**kw):
        if cost_fails:
            raise ValueError("no price for model")
        return 0.001

    fake = types.SimpleNamespace(
        completion=completion, completion_cost=completion_cost, suppress_debug_info=False
    )
    monkeypatch.setitem(sys.modules, "litellm", fake)
    return seen


def test_provider_adapter_maps_response(monkeypatch):
    seen = _fake_litellm(monkeypatch)
    res = providers.complete("gemini/x", [{"role": "user", "content": "hi"}])
    assert (res.content, res.tokens_in, res.tokens_out, res.cost) == ("hi there", 7, 2, 0.001)
    assert seen["model"] == "gemini/x" and seen["num_retries"] == 0
    assert "max_tokens" not in seen
    providers.complete("gemini/x", [{"role": "user", "content": "hi"}], max_tokens=50)
    assert seen["max_tokens"] == 50


def test_provider_adapter_cost_falls_back_to_zero(monkeypatch):
    _fake_litellm(monkeypatch, cost_fails=True)
    res = providers.complete("unknown/model", [{"role": "user", "content": "hi"}])
    assert res.cost == 0.0 and res.tokens_in == 7
