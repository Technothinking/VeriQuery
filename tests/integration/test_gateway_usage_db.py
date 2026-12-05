import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from sqlalchemy import text

from analytics_agent.core.ids import new_run_id
from analytics_agent.db.session import get_rw_engine
from analytics_agent.gateway import providers, usage
from analytics_agent.gateway.app import create_gateway_app
from analytics_agent.gateway.providers import ProviderResult

pytestmark = [pytest.mark.week2, pytest.mark.integration]
load_dotenv()


@pytest.fixture
def run_id():
    rid = new_run_id()
    yield rid
    with get_rw_engine().begin() as conn:
        conn.execute(
            text("DELETE FROM app.gateway_usage WHERE run_id = CAST(:r AS uuid)"), {"r": rid}
        )


def test_log_and_aggregate(run_id):
    rid = usage.parse_run_id(run_id)
    kw = dict(run_id=rid, caller="pytest", cache_hit=False, fallback_used=False)
    assert usage.log_usage(tier="fast", model="m1", tokens_in=10, tokens_out=5,
                           cost=0.001, latency_ms=100, **kw)  # fmt: skip
    assert usage.log_usage(tier="strong", model="m2", tokens_in=20, tokens_out=0,
                           cost=0.0, latency_ms=300, error="boom", **kw)  # fmt: skip

    rep = usage.get_usage(run_id=run_id)
    assert rep.totals.calls == 2 and rep.totals.errors == 1
    assert rep.totals.tokens_in == 30 and rep.totals.tokens_out == 5
    assert rep.totals.cost == pytest.approx(0.001)
    assert rep.totals.avg_latency_ms == pytest.approx(200.0)
    assert set(rep.by_tier) == {"fast", "strong"}
    assert rep.by_tier["strong"].errors == 1
    assert len(rep.recent) == 2 and rep.recent[0].run_id == run_id


def test_chat_endpoint_writes_a_usage_row(monkeypatch, run_id):
    monkeypatch.setattr(providers, "complete", lambda **kw: ProviderResult("ok", 12, 4, 0.0005))
    client = TestClient(create_gateway_app())
    body = {
        "tier": "fast",
        "messages": [{"role": "user", "content": "ping"}],
        "run_id": run_id,
        "caller": "pytest",
    }
    assert client.post("/gateway/v1/chat", json=body).status_code == 200

    rep = client.get(f"/gateway/v1/usage?run_id={run_id}").json()
    assert rep["totals"]["calls"] == 1
    assert rep["totals"]["tokens_in"] == 12 and rep["totals"]["tokens_out"] == 4
    assert rep["recent"][0]["caller"] == "pytest"
