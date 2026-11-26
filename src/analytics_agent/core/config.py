"""Minimal config helpers (the full settings loader is built on Week 1, Day 6)."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = PROJECT_ROOT / "configs"


@lru_cache
def load_settings() -> dict:
    path = CONFIG_DIR / "settings.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def embedding_dim() -> int:
    env = os.getenv("EMBEDDING_DIM")
    if env:
        return int(env)
    return int(load_settings().get("embedding", {}).get("dim", 768))


def sql_timeout_ms() -> int:
    return int(load_settings()["limits"]["sql_timeout_ms"])
