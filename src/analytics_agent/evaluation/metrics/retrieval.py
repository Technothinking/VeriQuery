"""Retrieval metrics (Week 2, Day 6).

A hit matches a gold source when hit["path"] starts with the gold string, so
"analyst_notes/x.md" matches every chunk of that note and a column path matches itself.
Tree `context` hits are never ranked.
"""

from __future__ import annotations

from statistics import mean


def ranked_paths(hits: list[dict]) -> list[str]:
    return [h["path"] for h in hits if h.get("role") != "context"]


def _matches(path: str, gold: str) -> bool:
    return path.startswith(gold)


def recall_at_k(paths: list[str], gold: list[str], k: int = 3) -> float:
    """Share of gold sources found in the top k."""
    if not gold:
        return 0.0
    top = paths[:k]
    return sum(any(_matches(p, g) for p in top) for g in gold) / len(gold)


def hit_at_k(paths: list[str], gold: list[str], k: int = 3) -> bool:
    return any(_matches(p, g) for p in paths[:k] for g in gold)


def reciprocal_rank(paths: list[str], gold: list[str]) -> float:
    for i, p in enumerate(paths, 1):
        if any(_matches(p, g) for g in gold):
            return 1.0 / i
    return 0.0


def metric_exact(hits: list[dict], gold: list[str]) -> bool:
    """True if the first metric-definition hit is exactly the gold metric."""
    for h in hits:
        if h.get("role") != "context" and h.get("doc_id") == "metrics":
            return h["path"] == gold[0]
    return False


def average(values: list[float | bool]) -> float:
    return round(mean(float(v) for v in values), 3) if values else 0.0
