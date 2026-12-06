"""Cached embedder (Week 2, Day 5).

Wraps GatewayClient.embed with a persistent cache, so re-ingesting unchanged notes and
re-running the retrieval eval cost no embedding calls (important on the free tier).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Protocol

from analytics_agent.core.config import PROJECT_ROOT, get_settings
from analytics_agent.gateway.client import GatewayClient

CACHE_PATH = PROJECT_ROOT / "data" / "generated" / "embeddings_cache.json"


class Embedder(Protocol):
    def embed(self, texts: list[str], run_id: str | None = None) -> list[list[float]]: ...


class CachedEmbedder:
    def __init__(
        self,
        client: GatewayClient | None = None,
        *,
        model: str | None = None,
        dim: int | None = None,
        cache_path: Path = CACHE_PATH,
        batch_size: int | None = None,
        caller: str = "vector_rag",
    ):
        cfg = get_settings().embedding
        self.client = client or GatewayClient()
        self.model = model or cfg.model
        self.dim = dim or cfg.dim
        self.batch_size = batch_size or cfg.batch_size
        self.cache_path = Path(cache_path)
        self.caller = caller
        self.cache = self._load()
        self.calls = 0
        self.hits = 0

    def _load(self) -> dict[str, list[float]]:
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(json.dumps(self.cache), encoding="utf-8")

    def _key(self, text: str) -> str:
        return hashlib.sha256(f"{self.model}|{self.dim}|{text}".encode()).hexdigest()

    def embed(self, texts: list[str], run_id: str | None = None) -> list[list[float]]:
        keys = [self._key(t) for t in texts]
        missing: dict[str, str] = {}
        for k, t in zip(keys, texts, strict=True):
            if k in self.cache:
                self.hits += 1
            else:
                missing[k] = t
        items = list(missing.items())
        for i in range(0, len(items), self.batch_size):
            batch = items[i : i + self.batch_size]
            resp = self.client.embed([t for _, t in batch], caller=self.caller, run_id=run_id)
            self.calls += 1
            for (k, _), vec in zip(batch, resp.embeddings, strict=True):
                self.cache[k] = vec
            self._save()
        return [self.cache[k] for k in keys]
