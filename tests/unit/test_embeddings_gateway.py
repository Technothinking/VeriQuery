from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from analytics_agent.gateway import embeddings, providers, usage
from analytics_agent.gateway.app import create_gateway_app
from analytics_agent.gateway.providers import EmbedResult

pytestmark = pytest.mark.week2

URL = "/gateway/v1/embeddings"
DIM = 4


@pytest.fixture
def setup(monkeypatch):
    state = SimpleNamespace(
        cfg=SimpleNamespace(model="p/embed", dim=DIM, rpm=None, batch_size=2, send_dimensions=True),
        logged=[],
        calls=[],
    )
    monkeypatch.setattr(embeddings, "get_settings", lambda: SimpleNamespace(embedding=state.cfg))
    monkeypatch.setattr(usage, "log_usage", lambda **kw: state.logged.append(kw) or 1)
    state.client = TestClient(create_gateway_app())
    return state


def _ok(state, dim=DIM):
    def fake(*, model, texts, dimensions=None, timeout_s=None):
        state.calls.append({"model": model, "n": len(texts), "dimensions": dimensions})
        return EmbedResult([[0.1] * dim for _ in texts], tokens_in=3 * len(texts), cost=0.0001)

    return fake


def test_batches_and_logs_usage(setup, monkeypatch):
    monkeypatch.setattr(providers, "embed", _ok(setup))
    r = setup.client.post(URL, json={"texts": ["a", "b", "c"], "caller": "t"})
    assert r.status_code == 200
    data = r.json()
    assert len(data["embeddings"]) == 3 and data["dim"] == DIM and data["model"] == "p/embed"
    assert data["tokens_in"] == 9
    assert [c["n"] for c in setup.calls] == [2, 1]
    assert all(c["dimensions"] == DIM for c in setup.calls)
    assert len(setup.logged) == 2 and all(row["tier"] == "embed" for row in setup.logged)


def test_dimensions_not_sent_when_disabled(setup, monkeypatch):
    setup.cfg.send_dimensions = False
    monkeypatch.setattr(providers, "embed", _ok(setup))
    assert setup.client.post(URL, json={"texts": ["a"]}).status_code == 200
    assert setup.calls[0]["dimensions"] is None


def test_provider_failure_is_502_and_logged(setup, monkeypatch):
    def boom(**kw):
        raise RuntimeError("provider down")

    monkeypatch.setattr(providers, "embed", boom)
    r = setup.client.post(URL, json={"texts": ["a"]})
    assert r.status_code == 502 and r.json()["error"]["code"] == "gateway_error"
    assert "provider down" in setup.logged[0]["error"]


def test_wrong_dimension_is_rejected(setup, monkeypatch):
    monkeypatch.setattr(providers, "embed", _ok(setup, dim=DIM + 1))
    r = setup.client.post(URL, json={"texts": ["a"]})
    assert r.status_code == 502
    assert r.json()["error"]["details"]["expected_dim"] == DIM


def test_blank_text_is_422(setup):
    assert setup.client.post(URL, json={"texts": ["ok", "  "]}).status_code == 422
    assert setup.client.post(URL, json={"texts": []}).status_code == 422


def test_unconfigured_model_is_config_error(setup):
    setup.cfg.model = "TBD"
    r = setup.client.post(URL, json={"texts": ["a"]})
    assert r.status_code == 500 and r.json()["error"]["code"] == "config_error"


def test_rate_limit_rejects_when_wait_too_long(setup, monkeypatch):
    setup.cfg.rpm = 1
    setup.cfg.batch_size = 1
    monkeypatch.setattr(embeddings, "MAX_WAIT_S", 0.0)
    monkeypatch.setattr(providers, "embed", _ok(setup))
    r = setup.client.post(URL, json={"texts": ["a", "b"]})
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"
    assert len(setup.calls) == 1
