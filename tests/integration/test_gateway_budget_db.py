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


def _log(rid, tier, tokens_in, tokens_out, cost):
    return usage.log_usage(
        run_id=rid, caller="pytest", tier=tier, model="m",
        tokens_in=tokens_in, tokens_out=tokens_out, cost=cost, latency_ms=1,
    )  # fmt: skip


def test_run_spend_sums_per_tier(run_id):
    rid = usage.parse_run_id(run_id)
    _log(rid, "strong", 100, 50, 0.2)
    _log(rid, "strong", 10, 0, 0.1)
    _log(rid, "fast", 999, 1, 9.0)
    cost, tokens = usage.run_spend(rid, "strong")
    assert cost == pytest.approx(0.3) and tokens == 160
    assert usage.run_spend(rid, "judge") == (0.0, 0)


def test_budget_blocks_only_the_exhausted_tier(monkeypatch, run_id):
    _log(usage.parse_run_id(run_id), "strong", 10, 10, 9.0)  # far above the strong budget
    monkeypatch.setattr(providers, "complete", lambda **kw: ProviderResult("ok", 1, 1, 0.0))
    client = TestClient(create_gateway_app())
    body = {
        "tier": "strong",
        "messages": [{"role": "user", "content": f"budget test {run_id}"}],
        "run_id": run_id,
        "caller": "pytest",
    }
    r = client.post("/gateway/v1/chat", json=body)
    assert r.status_code == 429 and r.json()["error"]["code"] == "budget_exceeded"
    assert client.post("/gateway/v1/chat", json={**body, "tier": "fast"}).status_code == 200
