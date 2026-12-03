import pytest
from pydantic import ValidationError

from analytics_agent.core.config import (
    EnvSettings,
    GatewayConfig,
    embedding_dim,
    get_settings,
    load_settings,
    parse_users,
    sql_timeout_ms,
)

pytestmark = pytest.mark.week1


def test_settings_load_and_types():
    s = get_settings()
    assert s.limits.sql_row_cap > 0
    assert 0.0 <= s.thresholds.min_confidence <= 1.0
    assert s.embedding.dim > 0
    assert get_settings() is s  # cached


def test_limits_match_yaml_and_legacy_helpers():
    raw = load_settings()
    s = get_settings()
    assert s.limits.sql_timeout_ms == raw["limits"]["sql_timeout_ms"] == sql_timeout_ms()
    assert s.limits.max_sql_attempts == 3


def test_embedding_dim_env_override(monkeypatch):
    monkeypatch.setenv("EMBEDDING_DIM", "384")
    assert embedding_dim() == 384


def test_embedding_dim_default_comes_from_yaml(monkeypatch):
    monkeypatch.delenv("EMBEDDING_DIM", raising=False)
    assert embedding_dim() == load_settings()["embedding"]["dim"]


def test_gateway_has_all_three_tiers():
    tiers = get_settings().gateway.tiers
    assert set(tiers) >= {"fast", "strong", "judge"}
    assert tiers["judge"].cache is False
    assert all(t.per_run_budget_usd > 0 for t in tiers.values())


def test_gateway_missing_tier_is_rejected():
    tier = {"primary": "a", "fallback": "b", "per_run_budget_usd": 0.1}
    with pytest.raises(ValidationError):
        GatewayConfig(tiers={"fast": tier})


def test_users_loaded():
    users = get_settings().users
    assert {"analyst_1", "regional_north"} <= set(users)
    assert users["regional_north"].region_scope == ["North"]
    assert "customers" not in users["regional_north"].allowed_tables


def test_duplicate_users_rejected():
    u = {"user_id": "a", "role": "analyst"}
    with pytest.raises(ValueError):
        parse_users({"users": [u, u]})


def test_sql_policy_is_consistent_with_limits():
    s = get_settings()
    assert s.sql_policy.require_limit is True
    assert s.sql_policy.default_limit <= s.limits.sql_row_cap
    assert {"customers.email", "customers.phone"} <= set(s.sql_policy.blocked_columns)
    assert set(s.sql_policy.allowed_tables) == {
        "customers", "products", "orders", "order_items", "returns", "marketing_spend",
    }  # fmt: skip


def test_env_settings_reads_environment(monkeypatch):
    monkeypatch.setenv("DATA_SEED", "7")
    monkeypatch.setenv("GATEWAY_URL", "http://gw:9000")
    env = EnvSettings(_env_file=None)
    assert env.data_seed == 7
    assert env.gateway_url == "http://gw:9000"
