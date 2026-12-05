"""Vectorless tree navigator (Week 2, Day 4).

Starts at the root of a tree, asks a chooser which children are relevant, descends up to a depth
cap, and returns the reached nodes with their path as provenance. No embeddings: the model
reads the summaries written by the builder.

Run (gateway must be running for LLM mode):
    python -m analytics_agent.rag.tree_index.navigator "How is repeat rate defined?"
    python -m analytics_agent.rag.tree_index.navigator "..." --keyword      # no LLM
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import select

from analytics_agent.core.errors import AgentError
from analytics_agent.core.logging import configure_logging, get_logger
from analytics_agent.db.models import TreeNode
from analytics_agent.db.session import rw_session
from analytics_agent.gateway.client import GatewayClient
from analytics_agent.rag.tree_index.builder import DICT_DOC, METRICS_DOC, gateway_up
from analytics_agent.rag.tree_index.models import (
    NavigationResult,
    NavigationStep,
    TreeHit,
    TreeNodeSpec,
)

log = get_logger(__name__)

DEFAULT_BRANCH_LIMITS = {"root": 2, "domain": 3, "table": 6}
DEFAULT_BRANCH = 3


# ---------------------------------------------------------------- loading from the database
def _assign_kinds(root: TreeNodeSpec) -> None:
    """The DB has no `kind` column, so it is inferred from level, path and shape."""
    for n in root.walk():
        last = n.path.rsplit("/", 1)[-1]
        if n.level == 0:
            n.kind = "root"
        elif not n.children and last in ("join_rules", "usage_notes"):
            n.kind = last
        elif not n.children and n.level == 1:
            n.kind = "metric"
        elif not n.children:
            n.kind = "column"
        elif n.level == 1:
            n.kind = "domain"
        else:
            n.kind = "table"


def load_tree(doc_id: str) -> TreeNodeSpec:
    with rw_session() as session:
        rows = session.scalars(
            select(TreeNode).where(TreeNode.doc_id == doc_id).order_by(TreeNode.node_id)
        ).all()
    if not rows:
        raise LookupError(f"no tree stored for doc_id '{doc_id}'. Run: make tree")
    specs = {
        r.node_id: TreeNodeSpec(
            doc_id=r.doc_id,
            title=r.title,
            level=r.level,
            path=r.path,
            kind="",
            content=r.content or "",
            summary=r.summary or "",
            node_id=r.node_id,
        )
        for r in rows
    }
    root = None
    for r in rows:  # node_id order = insertion order, so children keep their original order
        if r.parent_id is None:
            root = specs[r.node_id]
        else:
            specs[r.parent_id].children.append(specs[r.node_id])
    assert root is not None
    _assign_kinds(root)
    return root


# ---------------------------------------------------------------- choosers
@dataclass
class Choice:
    children: list[TreeNodeSpec]
    method: str
    llm_calls: int = 0


class Chooser(Protocol):
    def choose(
        self, question: str, node: TreeNodeSpec, limit: int, run_id: str | None = None
    ) -> Choice: ...


STOPWORDS = {
    "the", "and", "for", "how", "what", "why", "did", "does", "are", "was", "were", "our",
    "per", "with", "from", "that", "this", "than", "which", "who", "whom", "can", "could",
    "you", "your", "all", "any", "has", "have", "had", "not", "but", "into", "about",
    "show", "tell", "give", "list", "get",
}  # fmt: skip


def _tokens(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z0-9]+", (text or "").lower()):  # splits snake_case and dots
        if len(w) < 3 or w in STOPWORDS:
            continue
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.add(w)
    return out


class KeywordChooser:
    """Lexical overlap between the question and a child's title (x2) and summary."""

    def choose(
        self, question: str, node: TreeNodeSpec, limit: int, run_id: str | None = None
    ) -> Choice:
        q = _tokens(question)
        scored = []
        for i, child in enumerate(node.children):
            score = 2 * len(q & _tokens(child.title)) + len(q & _tokens(child.summary))
            if score > 0:
                scored.append((-score, i, child))
        scored.sort(key=lambda t: (t[0], t[1]))
        return Choice([c for _, _, c in scored[:limit]], "keyword", 0)


SYSTEM_PROMPT = (
    "You navigate a hierarchical index of a data-warehouse knowledge base to find the parts "
    "needed to answer an analytics question. At each step you see the current node and its "
    "children (number, title, summary). Select the children that are relevant to the question, "
    "at most {limit}. Include a child if the question needs its table, column, join rule, usage "
    "note or metric definition. Children named 'join rules' and 'usage notes' hold join "
    "conditions and pitfalls: select them when the question involves joining, aggregating, "
    'filtering or access limits. Reply with JSON only, no other text: {{"select": [numbers]}}. '
    'Use {{"select": []}} if nothing is relevant.'
)


def _parse_selection(text: str, n: int) -> list[int] | None:
    """Child numbers (1-based) from the model's answer, or None if it cannot be parsed."""
    match = re.search(r"\{.*\}|\[.*\]", text or "", re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return None
    if isinstance(data, dict):
        data = data.get("select")
    if not isinstance(data, list):
        return None
    picks: list[int] = []
    for item in data:
        if isinstance(item, bool):
            continue
        if isinstance(item, str) and item.strip().isdigit():
            item = int(item.strip())
        if isinstance(item, int) and 1 <= item <= n and item not in picks:
            picks.append(item)
    return picks


class LLMChooser:
    """Asks the gateway `fast` tier which children to open. Falls back to keywords."""

    def __init__(
        self,
        client: GatewayClient | None = None,
        tier: str = "fast",
        fallback: Chooser | None = None,
    ):
        self.client = client or GatewayClient()
        self.tier = tier
        self.fallback = fallback or KeywordChooser()

    def choose(
        self, question: str, node: TreeNodeSpec, limit: int, run_id: str | None = None
    ) -> Choice:
        children = node.children
        listing = "\n".join(f"{i}. {c.title}: {c.summary}" for i, c in enumerate(children, 1))
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT.format(limit=limit)},
            {
                "role": "user",
                "content": (
                    f"Question: {question}\n\nCurrent node: {node.path} - {node.summary}\n\n"
                    f"Children:\n{listing}"
                ),
            },
        ]
        try:
            resp = self.client.chat(
                messages, tier=self.tier, caller="tree_navigator", run_id=run_id
            )
        except AgentError as exc:
            log.warning("tree_choose_failed", path=node.path, error=exc.code)
            fb = self.fallback.choose(question, node, limit, run_id)
            return Choice(fb.children, "keyword_fallback", 0)

        picks = _parse_selection(resp.content, len(children))
        if picks is None:
            log.warning("tree_choose_unparsable", path=node.path)
            fb = self.fallback.choose(question, node, limit, run_id)
            return Choice(fb.children, "keyword_fallback", 1)
        return Choice([children[i - 1] for i in picks[:limit]], "llm", 1)


# ---------------------------------------------------------------- navigator
class TreeNavigator:
    def __init__(
        self,
        roots: dict[str, TreeNodeSpec],
        chooser: Chooser,
        *,
        max_depth: int = 4,
        max_llm_calls: int = 20,
        branch_limits: dict[str, int] | None = None,
        fallback: Chooser | None = None,
    ):
        if not roots:
            raise ValueError("at least one tree is required")
        self.roots = dict(roots)
        self.chooser = chooser
        self.max_depth = max_depth
        self.max_llm_calls = max_llm_calls
        self.branch_limits = branch_limits or DEFAULT_BRANCH_LIMITS
        self.fallback = fallback or KeywordChooser()
        self._parent: dict[str, TreeNodeSpec] = {}
        for root in self.roots.values():
            for node in root.walk():
                for child in node.children:
                    self._parent[child.path] = node

    @classmethod
    def from_db(
        cls,
        chooser: Chooser | None = None,
        doc_ids: tuple[str, ...] = (DICT_DOC, METRICS_DOC),
        **kwargs,
    ) -> TreeNavigator:
        roots = {d: load_tree(d) for d in doc_ids}
        return cls(roots, chooser or LLMChooser(), **kwargs)

    # ---- public API
    def navigate(
        self, question: str, doc_ids: list[str] | None = None, run_id: str | None = None
    ) -> NavigationResult:
        ids = list(doc_ids) if doc_ids else list(self.roots)
        unknown = [d for d in ids if d not in self.roots]
        if unknown:
            raise ValueError(f"unknown doc_id(s) {unknown}; available: {list(self.roots)}")
        result = NavigationResult(question=question)
        for doc in ids:
            self._navigate_doc(question, self.roots[doc], result, run_id)
        return result

    def as_runnable(self):
        """LangChain Runnable. Input: a question string, or {"question", "doc_ids", "run_id"}."""
        from langchain_core.runnables import RunnableLambda  # lazy: optional `agent` extra

        def _run(inp):
            if isinstance(inp, str):
                return self.navigate(inp)
            return self.navigate(
                inp["question"], doc_ids=inp.get("doc_ids"), run_id=inp.get("run_id")
            )

        return RunnableLambda(_run, name="tree_navigator")

    # ---- internals
    def _navigate_doc(
        self, question: str, root: TreeNodeSpec, result: NavigationResult, run_id: str | None
    ) -> None:
        frontier = [root]
        endpoints: list[TreeNodeSpec] = []
        for _ in range(self.max_depth):
            nxt: list[TreeNodeSpec] = []
            for node in frontier:
                if not node.children:
                    endpoints.append(node)
                else:
                    nxt.extend(self._select(question, node, result, run_id))
            frontier = nxt
            if not frontier:
                break
        endpoints.extend(frontier)  # nodes still open when the depth cap hit

        seen = {h.path for h in result.hits}
        for leaf in endpoints:
            for node in [*self._table_ancestors(leaf), leaf]:
                if node.path in seen:
                    continue
                seen.add(node.path)
                result.hits.append(self._hit(node, "leaf" if node is leaf else "context"))

    def _select(
        self, question: str, node: TreeNodeSpec, result: NavigationResult, run_id: str | None
    ) -> list[TreeNodeSpec]:
        children = node.children
        if len(children) == 1:  # nothing to choose between
            result.steps.append(NavigationStep(node.path, [children[0].path], "auto"))
            return list(children)
        limit = self.branch_limits.get(node.kind, DEFAULT_BRANCH)
        if result.llm_calls >= self.max_llm_calls:
            fb = self.fallback.choose(question, node, limit, run_id)
            choice = Choice(fb.children, "keyword_budget", 0)
        else:
            choice = self.chooser.choose(question, node, limit, run_id)
        result.llm_calls += choice.llm_calls
        result.steps.append(
            NavigationStep(node.path, [c.path for c in choice.children], choice.method)
        )
        return choice.children

    def _table_ancestors(self, node: TreeNodeSpec) -> list[TreeNodeSpec]:
        out = []
        cur = self._parent.get(node.path)
        while cur is not None:
            if cur.kind == "table":
                out.append(cur)
            cur = self._parent.get(cur.path)
        return list(reversed(out))

    def _hit(self, node: TreeNodeSpec, role: str) -> TreeHit:
        trail = [node.title]
        cur = self._parent.get(node.path)
        while cur is not None:
            trail.append(cur.title)
            cur = self._parent.get(cur.path)
        return TreeHit(
            doc_id=node.doc_id,
            path=node.path,
            title=node.title,
            kind=node.kind,
            level=node.level,
            summary=node.summary,
            content=node.content,
            trail=list(reversed(trail)),
            role=role,
            node_id=node.node_id,
        )


# ---------------------------------------------------------------- CLI
def main() -> None:
    sys.stdout.reconfigure(errors="replace")
    configure_logging()
    ap = argparse.ArgumentParser(description="Navigate the vectorless tree index.")
    ap.add_argument("question")
    ap.add_argument("--doc", choices=["all", DICT_DOC, METRICS_DOC], default="all")
    ap.add_argument("--keyword", action="store_true", help="keyword chooser, no LLM")
    ap.add_argument("--content", action="store_true", help="print full node content")
    ap.add_argument("--max-depth", type=int, default=4)
    args = ap.parse_args()

    if args.keyword:
        chooser: Chooser = KeywordChooser()
    else:
        client = GatewayClient()
        if not gateway_up(client.base_url):
            sys.exit(f"Gateway not reachable at {client.base_url}. Start it with: make gateway")
        chooser = LLMChooser(client)

    nav = TreeNavigator.from_db(chooser, max_depth=args.max_depth)
    result = nav.navigate(args.question, None if args.doc == "all" else [args.doc])

    print(f"\nQuestion: {args.question}\nLLM calls: {result.llm_calls}\n\nNavigation:")
    for s in result.steps:
        names = ", ".join(p.rsplit("/", 1)[-1] for p in s.chosen) or "(none)"
        print(f"  [{s.method}] {s.path} -> {names}")
    print("\nHits:")
    for h in result.hits:
        print(f"  {h.role:<7} {h.path}\n          {h.summary[:100]}")
        if args.content:
            print("\n".join("            " + line for line in h.content.splitlines()))
    if not result.hits:
        print("  (none)")


if __name__ == "__main__":
    main()
