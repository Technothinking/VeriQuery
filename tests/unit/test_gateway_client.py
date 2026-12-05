import json

import httpx
import pytest

from analytics_agent.core.errors import BudgetExceededError, GatewayError
from analytics_agent.gateway import client as client_mod
from analytics_agent.gateway.client import GatewayClient

pytestmark = pytest.mark.week2

MSGS = [{"role": "user", "content": "hi"}]


def _ok(content="hello"):
    return (200, {"content": content, "model": "m", "tier": "fast"})


def _gw(responses, **kw):
    calls = []

    def handler(request):
        calls.append(json.loads(request.content))
        status, body = responses[min(len(calls) - 1, len(responses) - 1)]
        return httpx.Response(status, json=body)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    return GatewayClient("http://gw", client=http, **kw), calls


@pytest.fixture
def sleeps(monkeypatch):
    recorded = []
    monkeypatch.setattr(client_mod.time, "sleep", lambda s: recorded.append(s))
    return recorded


def test_success_returns_chat_response(sleeps):
    gw, calls = _gw([_ok("hello")])
    out = gw.chat(MSGS, tier="fast", caller="t", run_id="r")
    assert out.content == "hello" and out.tier == "fast"
    assert calls[0]["tier"] == "fast" and calls[0]["caller"] == "t" and calls[0]["run_id"] == "r"
    assert "max_tokens" not in calls[0]


def test_rate_limit_waits_then_succeeds(sleeps):
    limited = {"error": {"code": "rate_limited", "details": {"retry_after_s": 2.0}}}
    gw, calls = _gw([(429, limited), _ok()])
    assert gw.chat(MSGS).content == "hello"
    assert len(calls) == 2 and sleeps == [2.5]


def test_budget_exceeded_raises_without_retry(sleeps):
    err = {"error": {"code": "budget_exceeded", "message": "spent", "details": {"tier": "fast"}}}
    gw, calls = _gw([(429, err)])
    with pytest.raises(BudgetExceededError) as exc:
        gw.chat(MSGS)
    assert exc.value.details == {"tier": "fast"} and len(calls) == 1


def test_persistent_failure_raises_gateway_error(sleeps):
    gw, calls = _gw([(502, {"error": {"code": "gateway_error"}})], max_retries=3)
    with pytest.raises(GatewayError):
        gw.chat(MSGS)
    assert len(calls) == 3


def test_empty_answer_retried_with_cache_bypass(sleeps):
    gw, calls = _gw([_ok("  "), _ok("real")])
    assert gw.chat(MSGS).content == "real"
    assert calls[0]["bypass_cache"] is False and calls[1]["bypass_cache"] is True
