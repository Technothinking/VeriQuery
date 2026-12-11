"""Retrieval router (Week 2, Day 6).

Classifies a question as tree, vector or both, runs the needed retrievers, and merges the
hits into the AgentState.retrieved_context shape.

Merge rule: tree hits have no score and vector hits have a cosine score, so they are never
compared. Leaves are interleaved (tree, vector, tree, ...) and deduped by `path`. Tree
`context` hits (parent tables) are appended after the ranked hits for the tree leaves that
were kept. Rank is the position among non-context hits.

Run (gateway must be running for LLM mode):
    python -m analytics_agent.rag.router "How is the 90-day repeat purchase rate defined?"
    python -m analytics_agent.rag.router "My repeat rate is 95%, is that right?" --keyword
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from itertools import zip_longest
from typing import Any, Protocol

from analytics_agent.core.errors import AgentError
from analytics_agent.core.logging import configure_logging, get_logger
from analytics_agent.gateway.client import GatewayClient

log = get_logger(__name__)

ROUTES = ("tree", "vector", "both")

# Definition / schema questions: what a metric, table, column or join IS.
TREE_SIGNALS = (
    "defin", "formula", "calculat", "comput", "sql pattern", "column", "table", "join",
    "grain", "allowed value", "what does", "represent", "meaning", "which column", "metric",
)  # fmt: skip
# Pitfall / how-to questions: something looks wrong, or "can I / should I".
VECTOR_SIGNALS = (
    "wrong", "right?", "correct?", "too high", "too low", "doubl", "inflat", "duplicat",
    "error", "denied", "fail", "pitfall", "trap", "quirk", "should i", "can i report",
    "can i get", "why does", "why is", "why are", "reconcil", "mismatch", "cancelled",
    "larger than", "how to handle", "not match",
)  # fmt: skip


@dataclass
class RouteDecision:
    route: str
    method: str  # rules | llm | rules_fallback
    llm_calls: int = 0


class Classifier(Protocol):
    def classify(self, question: str, run_id: str | None = None) -> RouteDecision: ...


class RuleClassifier:
    """Keyword signals. Only tree signals -> tree, only vector signals -> vector, else both."""

    def classify(self, question: str, run_id: str | None = None) -> RouteDecision:
        q = question.lower()
        t = any(s in q for s in TREE_SIGNALS)
        v = any(s in q for s in VECTOR_SIGNALS)
        route = "tree" if t and not v else "vector" if v and not t else "both"
        return RouteDecision(route, "rules")


SYSTEM_PROMPT = (
    "You route questions about a data warehouse to a knowledge source. 'tree' holds the data "
    "dictionary and metric definitions (what a table, column, join or metric is, and its exact "
    "SQL). 'vector' holds analyst notes about pitfalls and data quirks (why a number looks "
    "wrong, what to watch out for, policy and how-to). Use 'both' when the question needs a "
    'definition and also a pitfall. Reply with JSON only: {"route": "tree"} or '
    '{"route": "vector"} or {"route": "both"}.'
)


class LLMClassifier:
    """Gateway `fast` tier classification. Falls back to the rules on any problem."""

    def __init__(self, client: GatewayClient | None = None, fallback: Classifier | None = None):
        self.client = client or GatewayClient()
        self.fallback = fallback or RuleClassifier()

    def classify(self, question: str, run_id: str | None = None) -> RouteDecision:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Question: {question}"},
        ]
        try:
            resp = self.client.chat(messages, tier="fast", caller="retrieval_router", run_id=run_id)
        except AgentError as exc:
            log.warning("route_llm_failed", error=exc.code)
            fb = self.fallback.classify(question, run_id)
            return RouteDecision(fb.route, "rules_fallback", 0)
        match = re.search(r"\b(tree|vector|both)\b", (resp.content or "").lower())
        if not match:
            fb = self.fallback.classify(question, run_id)
            return RouteDecision(fb.route, "rules_fallback", 1)
        return RouteDecision(match.group(1), "llm", 1)


def _round_robin_by_doc(hits: list[dict]) -> list[dict]:
    """Alternate between tree docs (data_dictionary, metrics) so one doc cannot fill the top ranks."""
    groups: dict[str | None, list[dict]] = {}
    for h in hits:
        groups.setdefault(h.get("doc_id"), []).append(h)
    if len(groups) < 2:
        return hits
    return [h for tup in zip_longest(*groups.values()) for h in tup if h is not None]


# ---------------------------------------------------------------- merge
def merge_hits(
    route: str, tree_hits: list[dict], vector_hits: list[dict], limit: int = 6
) -> list[dict]:
    """Ranked leaves first (at most `limit`), then tree context for the kept tree leaves."""
    if route not in ROUTES:
        raise ValueError(f"unknown route '{route}'")
    leaves = _round_robin_by_doc([h for h in tree_hits if h.get("role") != "context"])
    context = [h for h in tree_hits if h.get("role") == "context"]

    if route == "tree":
        ranked = leaves
    elif route == "vector":
        ranked = list(vector_hits)
    else:
        ranked = [h for pair in zip_longest(leaves, vector_hits) for h in pair if h is not None]

    out: list[dict] = []
    seen: set[str] = set()
    for h in ranked:
        if h["path"] in seen:
            continue
        seen.add(h["path"])
        out.append(h)
        if len(out) >= limit:
            break

    tree_paths = [h["path"] for h in out if h.get("source") == "tree"]
    for c in context:
        if c["path"] in seen:
            continue
        if any(p.startswith(c["path"] + "/") or p == c["path"] for p in tree_paths):
            seen.add(c["path"])
            out.append(c)
    return out


# ---------------------------------------------------------------- router
@dataclass
class RetrievalResult:
    question: str
    route: str
    route_method: str
    hits: list[dict] = field(default_factory=list)
    llm_calls: int = 0

    def to_context(self) -> list[dict[str, Any]]:
        """Shape stored in AgentState.retrieved_context."""
        return self.hits


class RetrievalRouter:
    def __init__(
        self, navigator, vector_store, classifier: Classifier | None = None, limit: int = 6
    ):
        self.navigator = navigator
        self.vector = vector_store
        self.classifier = classifier or RuleClassifier()
        self.limit = limit

    @classmethod
    def from_db(cls, *, keyword: bool = False, llm_route: bool = False, limit: int = 6):
        from analytics_agent.rag.tree_index.navigator import (
            KeywordChooser,
            LLMChooser,
            TreeNavigator,
        )
        from analytics_agent.rag.vector.store import VectorStore

        chooser = KeywordChooser() if keyword else LLMChooser()
        classifier = LLMClassifier() if llm_route and not keyword else RuleClassifier()
        return cls(TreeNavigator.from_db(chooser), VectorStore(), classifier, limit)

    def gather(
        self, question: str, route: str = "both", run_id: str | None = None
    ) -> tuple[list[dict], list[dict], int]:
        """Raw tree and vector hits (as dicts) for the sources the route needs."""
        tree: list[dict] = []
        vec: list[dict] = []
        calls = 0
        if route in ("tree", "both"):
            nav = self.navigator.navigate(question, run_id=run_id)
            tree = nav.to_dicts()
            calls = nav.llm_calls
        if route in ("vector", "both"):
            vec = [h.to_dict() for h in self.vector.search(question, 5, run_id=run_id)]
        return tree, vec, calls

    def retrieve(
        self, question: str, run_id: str | None = None, route: str | None = None
    ) -> RetrievalResult:
        decision = (
            RouteDecision(route, "forced") if route else self.classifier.classify(question, run_id)
        )
        tree, vec, calls = self.gather(question, decision.route, run_id)
        hits = merge_hits(decision.route, tree, vec, self.limit)
        return RetrievalResult(
            question, decision.route, decision.method, hits, calls + decision.llm_calls
        )

    def as_runnable(self):
        from langchain_core.runnables import RunnableLambda  # lazy: optional `agent` extra

        def _run(inp):
            if isinstance(inp, str):
                return self.retrieve(inp)
            return self.retrieve(inp["question"], run_id=inp.get("run_id"), route=inp.get("route"))

        return RunnableLambda(_run, name="retrieval_router")


# ---------------------------------------------------------------- CLI
def main() -> None:
    from analytics_agent.rag.tree_index.builder import gateway_up

    sys.stdout.reconfigure(errors="replace")
    configure_logging()
    ap = argparse.ArgumentParser(description="Route a question and retrieve context.")
    ap.add_argument("question")
    ap.add_argument("--route", choices=ROUTES, help="force a route")
    ap.add_argument("--keyword", action="store_true", help="keyword tree chooser, no LLM")
    ap.add_argument("--llm-route", action="store_true", help="classify with the fast tier")
    ap.add_argument("--content", action="store_true")
    args = ap.parse_args()

    if not args.keyword:
        client = GatewayClient()
        if not gateway_up(client.base_url):
            sys.exit(f"Gateway not reachable at {client.base_url}. Start it with: make gateway")
    router = RetrievalRouter.from_db(keyword=args.keyword, llm_route=args.llm_route)
    res = router.retrieve(args.question, route=args.route)

    print(f"\nQuestion: {args.question}")
    print(f"Route: {res.route} ({res.route_method}), LLM calls: {res.llm_calls}\n")
    for i, h in enumerate(res.hits, 1):
        tag = f"{h['source']}/{h['role']}"
        print(f"{i:>2}. [{tag}] {h['path']}")
        if args.content:
            print("\n".join("        " + line for line in h["content"].splitlines()))
    if not res.hits:
        print("(no hits)")


if __name__ == "__main__":
    main()
