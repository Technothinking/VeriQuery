"""Configuration loader (Week 1, Day 6).

Two layers:
  * YAML files in configs/ hold behaviour (limits, thresholds, tiers, users, guardrail rules).
  * Environment / .env hold deployment values (DB URLs, gateway URL, seed, log level).

`load_settings()`, `embedding_dim()` and `sql_timeout_ms()` are kept as they were on Day 4
because the Alembic migrations and db/models.py import them. New code should use
`get_settings()`, which returns a fully validated, typed `Settings` object.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = PROJECT_ROOT / "configs"

REQUIRED_TIERS = {"fast", "strong", "judge"}


def _read_yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


# ------------------------------------------------------------------ legacy helpers (Day 4)
@lru_cache
def load_settings() -> dict:
    return _read_yaml(CONFIG_DIR / "settings.yaml")


def embedding_dim() -> int:
    env = os.getenv("EMBEDDING_DIM")
    if env:
        return int(env)
    return int(load_settings().get("embedding", {}).get("dim", 768))


def sql_timeout_ms() -> int:
    return int(load_settings()["limits"]["sql_timeout_ms"])


# ------------------------------------------------------------------ environment
class EnvSettings(BaseSettings):
    """Deployment values. Read from the process environment, then from <repo>/.env."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str | None = None
    agent_rw_url: str | None = None
    agent_ro_url: str | None = None
    gateway_url: str = "http://localhost:8001"
    data_seed: int = 42
    log_level: str = "INFO"
    embedding_dim: int | None = None  # optional override of settings.yaml


# ------------------------------------------------------------------ settings.yaml
class LimitsConfig(BaseModel):
    sql_row_cap: int = Field(gt=0)
    sql_timeout_ms: int = Field(gt=0)
    max_sql_attempts: int = Field(gt=0)


class ThresholdsConfig(BaseModel):
    approval_cost: float = Field(gt=0)
    min_confidence: float = Field(ge=0.0, le=1.0)


class EmbeddingConfig(BaseModel):
    model: str
    dim: int = Field(gt=0)
    rpm: int | None = Field(default=None, gt=0)
    batch_size: int = Field(default=32, gt=0, le=256)
    send_dimensions: bool = True


# ------------------------------------------------------------------ gateway_routing.yaml
class GatewayTierConfig(BaseModel):
    primary: str
    fallback: str
    per_run_budget_usd: float = Field(gt=0)
    per_run_max_tokens: int = Field(
        default=300_000, gt=0
    )  # input + output tokens, per run and tier
    timeout_s: float = Field(default=60.0, gt=0)
    rpm: int | None = Field(default=None, gt=0)  # requests per minute, per model; None = unlimited
    cache: bool = False


class GatewayConfig(BaseModel):
    tiers: dict[str, GatewayTierConfig]

    @field_validator("tiers")
    @classmethod
    def _all_tiers_present(cls, v: dict[str, GatewayTierConfig]):
        missing = REQUIRED_TIERS - set(v)
        if missing:
            raise ValueError(f"gateway_routing.yaml is missing tiers: {sorted(missing)}")
        return v


# ------------------------------------------------------------------ users.yaml
class UserConfig(BaseModel):
    user_id: str
    role: str
    allowed_tables: list[str] = Field(default_factory=list)
    region_scope: list[str] = Field(default_factory=list)


def parse_users(raw: dict[str, Any]) -> dict[str, UserConfig]:
    users = [UserConfig(**u) for u in raw.get("users", [])]
    ids = [u.user_id for u in users]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate user_id in users.yaml")
    return {u.user_id: u for u in users}


# ------------------------------------------------------------------ guardrails/*.yaml
class SqlPolicy(BaseModel):
    allowed_tables: list[str]
    blocked_columns: list[str] = Field(default_factory=list)  # "table.column"
    require_limit: bool = True
    default_limit: int = Field(gt=0)


class InputGuardConfig(BaseModel):
    injection_patterns: list[str] = Field(default_factory=list)
    pii_entities: list[str] = Field(default_factory=list)
    contact_request_patterns: list[str] = Field(default_factory=list)


class OutputGuardConfig(BaseModel):
    grounding: dict[str, Any] = Field(default_factory=dict)
    hedging: dict[str, Any] = Field(default_factory=dict)


# ------------------------------------------------------------------ aggregate
class Settings(BaseModel):
    limits: LimitsConfig
    thresholds: ThresholdsConfig
    embedding: EmbeddingConfig
    env: EnvSettings
    gateway: GatewayConfig
    users: dict[str, UserConfig]
    sql_policy: SqlPolicy
    input_guard: InputGuardConfig
    output_guard: OutputGuardConfig


@lru_cache
def get_settings() -> Settings:
    raw = load_settings()
    env = EnvSettings()

    embedding = EmbeddingConfig(**raw["embedding"])
    if env.embedding_dim:
        embedding = embedding.model_copy(update={"dim": env.embedding_dim})

    guard_dir = CONFIG_DIR / "guardrails"
    return Settings(
        limits=LimitsConfig(**raw["limits"]),
        thresholds=ThresholdsConfig(**raw["thresholds"]),
        embedding=embedding,
        env=env,
        gateway=GatewayConfig(**_read_yaml(CONFIG_DIR / "gateway_routing.yaml")),
        users=parse_users(_read_yaml(CONFIG_DIR / "users.yaml")),
        sql_policy=SqlPolicy(**_read_yaml(guard_dir / "sql_policy.yaml")),
        input_guard=InputGuardConfig(**_read_yaml(guard_dir / "input.yaml")),
        output_guard=OutputGuardConfig(**_read_yaml(guard_dir / "output.yaml")),
    )


def reload_settings() -> Settings:
    """Drop both caches and re-read everything (tests, or after editing a YAML)."""
    load_settings.cache_clear()
    get_settings.cache_clear()
    return get_settings()
