import json

import httpx
import pytest

from analytics_agent.core.errors import GatewayError, InputRejected
from analytics_agent.gateway import client as client_mod
from analytics_agent.gateway.client import GatewayClient

pytestmark = pytest.mark.week2

OK = (200, {"embeddings": [[0.1, 0.2]], "model": "m", "dim": 2})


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


def test_embed_success(sleeps):
    gw, calls = _gw([OK])
    out = gw.embed(["hello"], caller="t")
    assert out.embeddings == [[0.1, 0.2]] and out.dim == 2
    assert calls[0] == {"texts": ["hello"], "caller": "t"}


def test_embed_waits_on_rate_limit(sleeps):
    limited = {"error": {"code": "rate_limited", "details": {"retry_after_s": 2.0}}}
    gw, calls = _gw([(429, limited), OK])
    assert gw.embed(["a"]).model == "m"
    assert len(calls) == 2 and sleeps == [2.5]


def test_embed_validation_error_is_not_retried(sleeps):
    gw, calls = _gw([(422, {"detail": "bad"})])
    with pytest.raises(InputRejected):
        gw.embed(["a"])
    assert len(calls) == 1


def test_embed_persistent_failure_raises(sleeps):
    gw, calls = _gw([(502, {"error": {"code": "gateway_error"}})], max_retries=3)
    with pytest.raises(GatewayError):
        gw.embed(["a"])
    assert len(calls) == 3
