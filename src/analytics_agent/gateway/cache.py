"""Exact-match response cache (Week 2, Day 2).

In-memory and per gateway process, so it resets on restart. A semantic cache is on the
plan's cut-list; exact match is enough for repeated prompts (retries, evaluation reruns).
Only used when the tier has `cache: true` and temperature is 0.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock


@dataclass(frozen=True)
class CachedEntry:
    content: str
    model: str


def is_enabled() -> bool:
    """Global kill switch: GATEWAY_CACHE_ENABLED=false turns the cache off."""
    return os.getenv("GATEWAY_CACHE_ENABLED", "true").strip().lower() not in {
        "0",
        "false",
        "no",
        "off",
    }


def should_use(tier_cache: bool, temperature: float, bypass: bool) -> bool:
    return bool(tier_cache) and not bypass and temperature == 0 and is_enabled()


def make_key(
    tier: str, model: str, messages: list[dict], temperature: float, max_tokens: int | None
) -> str:
    payload = json.dumps(
        {
            "tier": tier,
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class ExactCache:
    def __init__(
        self,
        max_entries: int = 1000,
        ttl_s: float = 3600.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.max_entries = max_entries
        self.ttl_s = ttl_s
        self._clock = clock
        self._data: OrderedDict[str, tuple[float, CachedEntry]] = OrderedDict()
        self._lock = Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> CachedEntry | None:
        with self._lock:
            item = self._data.get(key)
            if item is not None and self._clock() - item[0] >= self.ttl_s:
                del self._data[key]
                item = None
            if item is None:
                self.misses += 1
                return None
            self._data.move_to_end(key)
            self.hits += 1
            return item[1]

    def put(self, key: str, entry: CachedEntry) -> None:
        with self._lock:
            self._data[key] = (self._clock(), entry)
            self._data.move_to_end(key)
            while len(self._data) > self.max_entries:
                self._data.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self.hits = 0
            self.misses = 0

    def stats(self) -> dict:
        with self._lock:
            return {
                "entries": len(self._data),
                "hits": self.hits,
                "misses": self.misses,
                "max_entries": self.max_entries,
                "ttl_s": self.ttl_s,
            }


exact_cache = ExactCache(
    max_entries=int(os.getenv("GATEWAY_CACHE_MAX", "1000")),
    ttl_s=float(os.getenv("GATEWAY_CACHE_TTL_S", "3600")),
)
