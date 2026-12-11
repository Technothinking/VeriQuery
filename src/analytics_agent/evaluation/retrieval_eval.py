"""Retrieval evaluation (Week 2, Day 6): tree vs vector vs hybrid vs router.

Tree and vector hits are gathered once per question (cached on disk), then the four modes are
derived from the same hits by the router's merge rule, so the eval costs the union of both
retrievers once.

Run (gateway must be running unless --keyword):
    python -m analytics_agent.evaluation.retrieval_eval
    python -m analytics_agent.evaluation.retrieval_eval --keyword
    python -m analytics_agent.evaluation.retrieval_eval --fresh --verbose
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from analytics_agent.core.config import PROJECT_ROOT
from analytics_agent.evaluation.metrics import retrieval as m
from analytics_agent.rag.router import Classifier, RuleClassifier, merge_hits

DATASET = Path(__file__).parent / "datasets" / "retrieval_eval.jsonl"
CACHE_PATH = PROJECT_ROOT / "data" / "generated" / "retrieval_eval_cache.json"
RESULTS_PATH = PROJECT_ROOT / "data" / "generated" / "retrieval_eval_latest.json"

MODES = ("tree", "vector", "both", "router")
TYPES = ("definition", "schema", "pitfall")

GatherFn = Callable[[str], tuple[list[dict], list[dict]]]


def load_cases(path: Path = DATASET) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def evaluate(
    cases: list[dict],
    gather: GatherFn,
    classifier: Classifier | None = None,
    *,
    limit: int = 6,
    k: int = 3,
) -> dict:
    classifier = classifier or RuleClassifier()
    rows = []
    for case in cases:
        tree, vec = gather(case["question"])
        decision = classifier.classify(case["question"])
        row = {
            "id": case["id"],
            "type": case["type"],
            "question": case["question"],
            "gold": case["gold"],
            "route": decision.route,
            "expected_route": case.get("expected_route"),
            "modes": {},
        }
        for mode in MODES:
            route = decision.route if mode == "router" else mode
            hits = merge_hits(route, tree, vec, limit)
            paths = m.ranked_paths(hits)
            entry = {
                "recall": m.recall_at_k(paths, case["gold"], k),
                "hit": m.hit_at_k(paths, case["gold"], k),
                "rr": m.reciprocal_rank(paths, case["gold"]),
                "top": paths[:k],
            }
            if case["type"] == "definition" and mode in ("tree", "router"):
                entry["metric_exact"] = m.metric_exact(hits, case["gold"])
            row["modes"][mode] = entry
        rows.append(row)
    return {"rows": rows, "summary": summarize(rows)}


def summarize(rows: list[dict]) -> dict:
    out: dict = {"modes": {}, "route_accuracy": None, "metric_exact_tree": None}
    for mode in MODES:
        entry = {"recall@3": m.average([r["modes"][mode]["recall"] for r in rows])}
        entry["hit@3"] = m.average([r["modes"][mode]["hit"] for r in rows])
        entry["mrr"] = m.average([r["modes"][mode]["rr"] for r in rows])
        for t in TYPES:
            sub = [r["modes"][mode]["recall"] for r in rows if r["type"] == t]
            entry[f"recall@3[{t}]"] = m.average(sub)
        out["modes"][mode] = entry
    labelled = [r for r in rows if r["expected_route"]]
    if labelled:
        out["route_accuracy"] = m.average([r["route"] == r["expected_route"] for r in labelled])
    exact = [r["modes"]["tree"]["metric_exact"] for r in rows if r["type"] == "definition"]
    if exact:
        out["metric_exact_tree"] = f"{sum(exact)}/{len(exact)}"
    return out


# ---------------------------------------------------------------- caching and printing
def _key(question: str, mode: str) -> str:
    return hashlib.sha256(f"{mode}|{question}".encode()).hexdigest()


def make_cached_gather(router, mode: str, fresh: bool, cache_path: Path = CACHE_PATH) -> GatherFn:
    try:
        cache = {} if fresh else json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}

    def gather(question: str):
        key = _key(question, mode)
        if key not in cache:
            tree, vec, _ = router.gather(question, "both")
            cache[key] = {"tree": tree, "vector": vec}
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(cache), encoding="utf-8")
            print(f"  gathered: {question[:70]}")
        return cache[key]["tree"], cache[key]["vector"]

    return gather


def print_report(result: dict, verbose: bool = False) -> None:
    s = result["summary"]
    cols = ["recall@3", "hit@3", "mrr", *[f"recall@3[{t}]" for t in TYPES]]
    print("\n" + f"{'mode':<8}" + "".join(f"{c:>20}" for c in cols))
    for mode in MODES:
        e = s["modes"][mode]
        print(f"{mode:<8}" + "".join(f"{e[c]:>20.3f}" for c in cols))
    print(f"\nRoute accuracy vs expected: {s['route_accuracy']}")
    print(f"Exact metric definition (tree mode, 10 definition questions): {s['metric_exact_tree']}")
    if verbose:
        print("\nMisses (recall@3 < 1 in router mode):")
        for r in result["rows"]:
            e = r["modes"]["router"]
            if e["recall"] < 1:
                print(f"- {r['id']} [{r['route']}] {r['question']}")
                print(f"    gold: {r['gold']}\n    top3: {e['top']}")


def main() -> None:
    from analytics_agent.core.logging import configure_logging
    from analytics_agent.gateway.client import GatewayClient
    from analytics_agent.rag.router import RetrievalRouter
    from analytics_agent.rag.tree_index.builder import gateway_up

    sys.stdout.reconfigure(errors="replace")
    configure_logging()
    ap = argparse.ArgumentParser(description="Retrieval eval: tree vs vector vs hybrid vs router.")
    ap.add_argument("--keyword", action="store_true", help="keyword tree chooser, no LLM")
    ap.add_argument("--llm-route", action="store_true", help="LLM route classifier")
    ap.add_argument("--fresh", action="store_true", help="ignore the on-disk retrieval cache")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    if not args.keyword:
        base = GatewayClient().base_url
        if not gateway_up(base):
            sys.exit(f"Gateway not reachable at {base}. Start it with: make gateway")

    router = RetrievalRouter.from_db(keyword=args.keyword, llm_route=args.llm_route)
    mode = "keyword" if args.keyword else "llm"
    gather = make_cached_gather(router, mode, args.fresh)
    result = evaluate(load_cases(), gather, router.classifier)
    print_report(result, args.verbose)

    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(
        json.dumps(
            {"ts": datetime.now().isoformat(), "chooser": mode, **result}, indent=2, default=str
        ),
        encoding="utf-8",
    )
    print(f"\nSaved to {RESULTS_PATH}")


if __name__ == "__main__":
    main()
