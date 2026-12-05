from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from analytics_agent.core.config import GatewayTierConfig
from analytics_agent.core.ids import new_run_id
from analytics_agent.gateway import cache, providers, ratelimit, router, usage
from analytics_agent.gateway.app import create_gateway_app
from analytics_agent.gateway.providers import ProviderResult

pytestmark = pytest.mark.week2

URL = "/gateway/v1/chat"
BODY = {"tier": "fast", "messages": [{"role": "user", "content": "hello"}], "caller": "t"}


def _cfg(**over):
    base = dict(
        primary="p/primary",
        fallback="p/fallback",
        per_run_budget_usd=0.5,
        per_run_max_tokens=1000,
        timeout_s=5,
        rpm=None,
        cache=False,
    )
    base.update(over)
    return GatewayTierConfig(**base)


@pytest.fixture
def setup(monkeypatch):
    state = SimpleNamespace(cfg=_cfg(), logged=[], calls=[], spend=(0.0, 0))
    monkeypatch.setattr(
        router,
        "get_settings",
        lambda: SimpleNamespace(
            gateway=SimpleNamespace(tiers={t: state.cfg for t in ("fast", "strong", "judge")})
        ),
    )
    monkeypatch.setattr(usage, "log_usage", lambda **kw: state.logged.append(kw) or 1)
    monkeypatch.setattr(usage, "run_spend", lambda run_id, tier: state.spend)
    state.client = TestClient(create_gateway_app())
    return state


def _provider(state, fail=()):
    def fake(*, model, **kw):
        state.calls.append(model)
        if model in fail:
            raise RuntimeError(f"{model} down")
        return ProviderResult(f"answer from {model}", 10, 5, 0.001)

    return fake


def test_primary_success_does_not_touch_fallback(setup, monkeypatch):
    monkeypatch.setattr(providers, "complete", _provider(setup))
    data = setup.client.post(URL, json=BODY).json()
    assert data["model"] == "p/primary" and data["fallback_used"] is False
    assert setup.calls == ["p/primary"]


def test_fallback_used_when_primary_fails(setup, monkeypatch):
    monkeypatch.setattr(providers, "complete", _provider(setup, fail={"p/primary"}))
    r = setup.client.post(URL, json=BODY)
    assert r.status_code == 200
    data = r.json()
    assert data["model"] == "p/fallback" and data["fallback_used"] is True
    assert data["content"] == "answer from p/fallback"
    assert setup.calls == ["p/primary", "p/fallback"]
    assert len(setup.logged) == 2
    assert "p/primary down" in setup.logged[0]["error"] and not setup.logged[0]["fallback_used"]
    assert setup.logged[1]["fallback_used"] is True and setup.logged[1].get("error") is None


def test_both_models_fail_returns_502(setup, monkeypatch):
    monkeypatch.setattr(providers, "complete", _provider(setup, fail={"p/primary", "p/fallback"}))
    r = setup.client.post(URL, json=BODY)
    assert r.status_code == 502 and r.json()["error"]["code"] == "gateway_error"
    assert len(setup.logged) == 2 and all(row["error"] for row in setup.logged)


def test_cache_hit_skips_provider(setup, monkeypatch):
    setup.cfg = _cfg(cache=True)
    monkeypatch.setattr(providers, "complete", _provider(setup))
    first = setup.client.post(URL, json=BODY).json()
    second = setup.client.post(URL, json=BODY).json()
    assert setup.calls == ["p/primary"]
    assert first["cache_hit"] is False and second["cache_hit"] is True
    assert second["content"] == first["content"]
    assert (second["tokens_in"], second["tokens_out"], second["cost"]) == (0, 0, 0.0)
    assert setup.logged[1]["cache_hit"] is True


@pytest.mark.parametrize("case", ["bypass_flag", "temperature", "cfg_off", "env_off"])
def test_cache_not_used_when_disallowed(setup, monkeypatch, case):
    body = dict(BODY)
    setup.cfg = _cfg(cache=True)
    if case == "bypass_flag":
        body["bypass_cache"] = True
    elif case == "temperature":
        body["temperature"] = 0.7
    elif case == "cfg_off":
        setup.cfg = _cfg(cache=False)
    else:
        monkeypatch.setenv("GATEWAY_CACHE_ENABLED", "false")
    monkeypatch.setattr(providers, "complete", _provider(setup))
    for _ in range(2):
        assert setup.client.post(URL, json=body).status_code == 200
    assert setup.calls == ["p/primary", "p/primary"]


def test_budget_cost_blocks_call(setup, monkeypatch):
    monkeypatch.setattr(providers, "complete", _provider(setup))
    setup.spend = (0.6, 0)
    r = setup.client.post(URL, json={**BODY, "run_id": new_run_id()})
    assert r.status_code == 429 and r.json()["error"]["code"] == "budget_exceeded"
    assert setup.calls == []


def test_budget_token_cap_blocks_call(setup, monkeypatch):
    monkeypatch.setattr(providers, "complete", _provider(setup))
    setup.spend = (0.0, 1000)
    r = setup.client.post(URL, json={**BODY, "run_id": new_run_id()})
    assert r.status_code == 429 and r.json()["error"]["code"] == "budget_exceeded"
    assert r.json()["error"]["details"]["max_tokens"] == 1000


def test_budget_not_applied_without_run_id_or_when_under(setup, monkeypatch):
    monkeypatch.setattr(providers, "complete", _provider(setup))
    setup.spend = (99.0, 10**9)  # would be over budget, but there is no run to charge
    assert setup.client.post(URL, json=BODY).status_code == 200
    setup.spend = (0.1, 10)
    assert setup.client.post(URL, json={**BODY, "run_id": new_run_id()}).status_code == 200


def test_cache_hit_served_even_when_budget_exhausted(setup, monkeypatch):
    setup.cfg = _cfg(cache=True)
    monkeypatch.setattr(providers, "complete", _provider(setup))
    assert setup.client.post(URL, json=BODY).status_code == 200
    setup.spend = (9.0, 0)
    r = setup.client.post(URL, json={**BODY, "run_id": new_run_id()})
    assert r.status_code == 200 and r.json()["cache_hit"] is True


def test_rate_limit_falls_over_then_rejects(setup, monkeypatch):
    setup.cfg = _cfg(rpm=1)
    monkeypatch.setattr(router, "MAX_WAIT_S", 0.0)  # never sleep in tests
    monkeypatch.setattr(providers, "complete", _provider(setup))
    r1 = setup.client.post(URL, json=BODY).json()
    r2 = setup.client.post(URL, json=BODY).json()
    assert (r1["model"], r1["fallback_used"]) == ("p/primary", False)
    assert (r2["model"], r2["fallback_used"]) == ("p/fallback", True)
    r3 = setup.client.post(URL, json=BODY)
    assert r3.status_code == 429 and r3.json()["error"]["code"] == "rate_limited"
    assert r3.json()["error"]["details"]["retry_after_s"] > 0
    assert setup.calls == ["p/primary", "p/fallback"]


def test_cache_admin_endpoints(setup, monkeypatch):
    setup.cfg = _cfg(cache=True)
    monkeypatch.setattr(providers, "complete", _provider(setup))
    for _ in range(2):
        setup.client.post(URL, json=BODY)
    stats = setup.client.get("/gateway/v1/cache").json()
    assert (stats["entries"], stats["hits"], stats["misses"]) == (1, 1, 1)
    assert setup.client.post("/gateway/v1/cache/clear").json() == {"cleared": True}
    stats = setup.client.get("/gateway/v1/cache").json()
    assert (stats["entries"], stats["hits"], stats["misses"]) == (0, 0, 0)


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_exact_cache_ttl_and_lru():
    clock = Clock()
    c = cache.ExactCache(max_entries=2, ttl_s=10, clock=clock)
    e = cache.CachedEntry
    c.put("a", e("A", "m"))
    c.put("b", e("B", "m"))
    assert c.get("a").content == "A"  # refreshes "a", so "b" is now the oldest
    c.put("c", e("C", "m"))
    assert c.get("b") is None and c.get("a") and c.get("c")
    clock.t = 11
    assert c.get("a") is None  # expired


def test_cache_key_is_stable_and_sensitive():
    m = [{"role": "user", "content": "x"}]
    k = cache.make_key("fast", "p/m", m, 0.0, None)
    assert k == cache.make_key("fast", "p/m", [dict(m[0])], 0.0, None)
    assert k != cache.make_key("strong", "p/m", m, 0.0, None)
    assert k != cache.make_key("fast", "p/other", m, 0.0, None)
    assert k != cache.make_key("fast", "p/m", [{"role": "user", "content": "y"}], 0.0, None)
    assert k != cache.make_key("fast", "p/m", m, 0.0, 100)


def test_sliding_window_limiter():
    clock = Clock()
    lim = ratelimit.SlidingWindowLimiter(window_s=60, clock=clock)
    assert lim.acquire("m", 2) == 0.0 and lim.acquire("m", 2) == 0.0
    assert lim.acquire("m", 2) == pytest.approx(60.0)
    assert lim.acquire("other", 2) == 0.0  # keys are independent
    clock.t = 30
    assert lim.acquire("m", 2) == pytest.approx(30.0)
    clock.t = 60
    assert lim.acquire("m", 2) == 0.0  # the window has slid past the first hits
    assert lim.acquire("m", None) == 0.0  # no limit configured
