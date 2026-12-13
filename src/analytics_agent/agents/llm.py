"""Shared helper for agent nodes: a gateway call that must return JSON (Week 3, Day 2)."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import TypeVar

import yaml
from pydantic import BaseModel, ValidationError

from analytics_agent.core.config import PROJECT_ROOT
from analytics_agent.core.logging import get_logger
from analytics_agent.gateway.client import GatewayClient

log = get_logger(__name__)

PROMPT_DIR = Path(__file__).parent / "prompts"
KNOWLEDGE_DIR = PROJECT_ROOT / "data" / "knowledge"

T = TypeVar("T", bound=BaseModel)


@lru_cache
def catalog() -> str:
    """Short list of tables and metrics, so prompts know what the warehouse can answer."""
    lines = ["Tables:"]
    for path in sorted((KNOWLEDGE_DIR / "data_dictionary").glob("*.yaml")):
        for table in yaml.safe_load(path.read_text(encoding="utf-8"))["tables"]:
            columns = ", ".join(c["name"] for c in table["columns"])
            lines.append(f"- {table['name']}({columns})")
    lines.append("Defined metrics:")
    metrics = yaml.safe_load((KNOWLEDGE_DIR / "metric_definitions.yaml").read_text("utf-8"))
    lines.extend(f"- {m['id']}: {m['name']}" for m in metrics["metrics"])
    return "\n".join(lines)


def load_prompt(name: str) -> str:
    text = (PROMPT_DIR / f"{name}.md").read_text(encoding="utf-8")
    return text.replace("{catalog}", catalog())


def parse_json(text: str, model: type[T]) -> T | None:
    """The first {...} block of the answer, validated. None if it does not fit."""
    match = re.search(r"\{.*\}", text or "", re.S)
    if not match:
        return None
    try:
        return model.model_validate(json.loads(match.group(0), strict=False))
    except (ValueError, ValidationError):
        return None


def ask_json(
    client: GatewayClient,
    model: type[T],
    *,
    system: str,
    user: str,
    tier: str,
    caller: str,
    run_id: str | None = None,
) -> T | None:
    """Two tries. The second skips the gateway cache, which may hold the bad answer.

    Gateway errors are not caught here: each node decides its own fallback.
    """
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    for attempt in (1, 2):
        response = client.chat(
            messages, tier=tier, caller=caller, run_id=run_id, bypass_cache=attempt > 1
        )
        parsed = parse_json(response.content, model)
        if parsed is not None:
            return parsed
        log.warning("llm_json_invalid", caller=caller, attempt=attempt)
    return None
