"""Tree index builder (Week 2, Day 3).

Turns data/knowledge/data_dictionary/*.yaml (domain -> table -> column) and
metric_definitions.yaml into rows of app.tree_nodes, with a one-sentence LLM summary per
node written bottom-up through the gateway `fast` tier.

Run (gateway must be running):  python -m analytics_agent.rag.tree_index.builder
Offline (no LLM):               python -m analytics_agent.rag.tree_index.builder --no-llm
Inspect the stored tree:        python -m analytics_agent.rag.tree_index.builder --show
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Protocol

import httpx
import yaml
from sqlalchemy import delete, select

from analytics_agent.core.config import PROJECT_ROOT, get_settings
from analytics_agent.core.logging import configure_logging, get_logger
from analytics_agent.db.models import TreeNode
from analytics_agent.db.session import rw_session
from analytics_agent.rag.tree_index.models import PARENT_KINDS, TreeNodeSpec

log = get_logger(__name__)

KNOWLEDGE_DIR = PROJECT_ROOT / "data" / "knowledge"
DICT_DIR = KNOWLEDGE_DIR / "data_dictionary"
METRICS_FILE = KNOWLEDGE_DIR / "metric_definitions.yaml"
SUMMARY_CACHE_PATH = PROJECT_ROOT / "data" / "generated" / "tree_summaries.json"

DICT_DOC = "data_dictionary"
METRICS_DOC = "metrics"
PROMPT_VERSION = "v1"  # bump to invalidate cached summaries after changing the prompt

SYSTEM_PROMPT = (
    "You write one-sentence index summaries for a retrieval tree over a data-warehouse "
    "knowledge base. A retrieval agent reads only the summary to decide whether to open the "
    "node, so say what the node is about and name the key tables, columns, metrics and "
    "pitfalls it covers. Rules: one sentence, at most 35 words, plain text, no markdown, no "
    "preamble, do not start with 'This node'. Use only facts from the text provided."
)


# ---------------------------------------------------------------- content renderers
def _one_line(text: object) -> str:
    return " ".join(str(text).split())


def _column_content(table: dict, col: dict) -> str:
    lines = [f"Column: {table['name']}.{col['name']}", f"Type: {col['type']}"]
    flags = []
    if col.get("primary_key"):
        flags.append("primary key")
    if col.get("foreign_key"):
        flags.append(f"foreign key -> {col['foreign_key']}")
    if col.get("blocked"):
        flags.append("BLOCKED (PII, never select)")
    if flags:
        lines.append("Flags: " + ", ".join(flags))
    if col.get("allowed_values"):
        lines.append("Allowed values: " + ", ".join(str(v) for v in col["allowed_values"]))
    lines.append("Description: " + _one_line(col["description"]))
    return "\n".join(lines)


def _table_content(table: dict, domain: str) -> str:
    lines = [
        f"Table: {table.get('schema', 'warehouse')}.{table['name']}",
        f"Domain: {domain}",
        f"Description: {_one_line(table['description'])}",
        f"Grain: {_one_line(table['grain'])}",
    ]
    if table.get("approx_rows"):
        lines.append(f"Approx rows: {table['approx_rows']}")
    lines.append("Columns: " + ", ".join(c["name"] for c in table["columns"]))
    return "\n".join(lines)


def _join_condition(jr: dict) -> str:
    # PyYAML (YAML 1.1) parses an unquoted `on:` key as the boolean True.
    cond = jr.get("on", jr.get(True))
    if cond is None:
        raise KeyError(f"join rule to {jr.get('to')!r} has no 'on' condition")
    return str(cond)


def _join_rules_content(table: dict) -> str:
    lines = [f"Join rules for {table['name']}:"]
    for jr in table["join_rules"]:
        line = f"- To {jr['to']}: {_join_condition(jr)} ({jr.get('cardinality', 'unspecified')})"
        if jr.get("note"):
            line += f". Note: {_one_line(jr['note'])}"
        lines.append(line)
    return "\n".join(lines)


def _usage_notes_content(table: dict) -> str:
    lines = [f"Usage notes for {table['name']}:"]
    lines.extend(f"- {_one_line(n)}" for n in table["usage_notes"])
    return "\n".join(lines)


def _metric_content(m: dict) -> str:
    lines = [
        f"Metric: {m['id']} ({m['name']})",
        f"Description: {_one_line(m['description'])}",
        f"Unit: {_one_line(m['unit'])}",
        "Tables: " + ", ".join(m["tables"]),
        "Parameters: " + ", ".join(m["parameters"]),
        "SQL pattern:",
        m["sql_pattern"].rstrip(),
    ]
    if m.get("breakdowns"):
        lines.append("Breakdowns: " + _one_line(m["breakdowns"]))
    lines.append("Caveats:")
    lines.extend(f"- {_one_line(c)}" for c in m["caveats"])
    return "\n".join(lines)


# ---------------------------------------------------------------- tree construction
def load_dictionary_tree(doc_id: str = DICT_DOC, dict_dir: Path = DICT_DIR) -> TreeNodeSpec:
    """root -> domain -> table -> (column | join_rules | usage_notes)."""
    root = TreeNodeSpec(
        doc_id,
        "Data dictionary",
        0,
        doc_id,
        "root",
        content=(
            "Warehouse data dictionary. One branch per domain, then per table, then per "
            "column, join rules and usage notes."
        ),
    )
    for path in sorted(dict_dir.glob("*.yaml")):
        d = yaml.safe_load(path.read_text(encoding="utf-8"))
        domain = TreeNodeSpec(
            doc_id,
            d["domain"],
            1,
            f"{doc_id}/{d['domain']}",
            "domain",
            content=(
                f"Domain: {d['domain']}\nDescription: {_one_line(d['description'])}\n"
                "Tables: " + ", ".join(t["name"] for t in d["tables"])
            ),
        )
        for t in d["tables"]:
            tpath = f"{domain.path}/{t['name']}"
            table = TreeNodeSpec(
                doc_id, t["name"], 2, tpath, "table", content=_table_content(t, d["domain"])
            )
            for c in t["columns"]:
                table.children.append(
                    TreeNodeSpec(
                        doc_id,
                        f"{t['name']}.{c['name']}",
                        3,
                        f"{tpath}/{c['name']}",
                        "column",
                        content=_column_content(t, c),
                    )
                )
            if t.get("join_rules"):
                table.children.append(
                    TreeNodeSpec(
                        doc_id,
                        f"{t['name']}: join rules",
                        3,
                        f"{tpath}/join_rules",
                        "join_rules",
                        content=_join_rules_content(t),
                    )
                )
            if t.get("usage_notes"):
                table.children.append(
                    TreeNodeSpec(
                        doc_id,
                        f"{t['name']}: usage notes",
                        3,
                        f"{tpath}/usage_notes",
                        "usage_notes",
                        content=_usage_notes_content(t),
                    )
                )
            domain.children.append(table)
        root.children.append(domain)
    return root


def load_metrics_tree(doc_id: str = METRICS_DOC, path: Path = METRICS_FILE) -> TreeNodeSpec:
    """root -> metric. Each metric leaf holds the full definition and exact SQL pattern."""
    root = TreeNodeSpec(
        doc_id,
        "Metric definitions",
        0,
        doc_id,
        "root",
        content=(
            "Business metric definitions. Each child is one metric with its exact definition, "
            "SQL pattern and caveats."
        ),
    )
    for m in yaml.safe_load(path.read_text(encoding="utf-8"))["metrics"]:
        root.children.append(
            TreeNodeSpec(
                doc_id, m["id"], 1, f"{doc_id}/{m['id']}", "metric", content=_metric_content(m)
            )
        )
    return root


# ---------------------------------------------------------------- summaries
def build_prompt(node: TreeNodeSpec) -> str:
    body = node.content
    if node.kind in PARENT_KINDS and node.children:
        body += "\n\nChildren:\n" + "\n".join(f"- {c.title}: {c.summary}" for c in node.children)
    return f"Node type: {node.kind}\nPath: {node.path}\n\n{body}"


def fallback_summary(node: TreeNodeSpec) -> str:
    """Deterministic summary used offline, and when the LLM is unavailable."""
    text = node.content
    for line in text.splitlines():
        if line.startswith("Description:"):
            text = line.removeprefix("Description:").strip()
            break
    first = _one_line(text).split(". ")[0].strip().rstrip(".")
    if node.kind in PARENT_KINDS and node.children:
        first += ". Covers: " + ", ".join(c.title for c in node.children[:8])
    return f"{node.title}: {first}."[:300]


def _clean(text: str | None) -> str:
    return " ".join((text or "").split()).strip().strip("`\"'")[:400]


def _error_of(resp: httpx.Response) -> dict:
    try:
        err = resp.json().get("error")
    except ValueError:
        return {}
    return err if isinstance(err, dict) else {}


class Summarizer(Protocol):
    def summarize(self, node: TreeNodeSpec) -> str: ...


class OfflineSummarizer:
    def summarize(self, node: TreeNodeSpec) -> str:
        return fallback_summary(node)


class GatewaySummarizer:
    """Summaries from the gateway `fast` tier, with a persistent local cache.

    Handles the free-tier limits: waits and retries on 429 rate_limited and on 502, and falls
    back to a deterministic summary (not cached) if the gateway keeps failing, so one bad
    call never aborts the whole build. Re-running only redoes the missing summaries.
    """

    def __init__(
        self,
        base_url: str,
        cache_path: Path = SUMMARY_CACHE_PATH,
        max_retries: int = 6,
        client: httpx.Client | None = None,
    ):
        self.url = base_url.rstrip("/") + "/gateway/v1/chat"
        self.cache_path = Path(cache_path)
        self.max_retries = max_retries
        self.client = client or httpx.Client(timeout=150)
        self.cache = self._load_cache()
        self.llm_summaries = 0
        self.cache_hits = 0
        self.fallbacks = 0

    def _load_cache(self) -> dict[str, str]:
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_cache(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            json.dumps(self.cache, ensure_ascii=False, indent=0), encoding="utf-8"
        )

    def summarize(self, node: TreeNodeSpec) -> str:
        prompt = build_prompt(node)
        key = hashlib.sha256(f"{PROMPT_VERSION}\n{SYSTEM_PROMPT}\n{prompt}".encode()).hexdigest()
        if key in self.cache:
            self.cache_hits += 1
            return self.cache[key]
        text = self._request(prompt)
        if text:
            self.cache[key] = text
            self._save_cache()
            self.llm_summaries += 1
            return text
        self.fallbacks += 1
        log.warning("tree_summary_fallback", path=node.path)
        return fallback_summary(node)

    def _request(self, prompt: str) -> str | None:
        bypass = False
        for attempt in range(1, self.max_retries + 1):
            body = {
                "tier": "fast",
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                "caller": "tree_builder",
                "temperature": 0.0,
                "bypass_cache": bypass,
            }
            try:
                resp = self.client.post(self.url, json=body)
            except httpx.HTTPError as exc:
                log.warning("tree_summary_http_error", error=type(exc).__name__, attempt=attempt)
                time.sleep(min(5 * attempt, 20))
                continue

            if resp.status_code == 200:
                text = _clean(resp.json().get("content"))
                if text:
                    return text
                bypass = True  # an empty answer may be cached by the gateway; skip its cache
                log.warning("tree_summary_empty", attempt=attempt)
                continue

            err = _error_of(resp)
            code = err.get("code")
            if resp.status_code == 429 and code == "rate_limited":
                wait = float(err.get("details", {}).get("retry_after_s", 5)) + 0.5
                time.sleep(wait)
                continue
            if code in {"budget_exceeded", "config_error", "input_rejected"}:
                log.warning("tree_summary_gateway_refused", code=code)
                return None
            time.sleep(min(5 * attempt, 20))  # 502 and anything else: back off and retry
        return None


def summarize_tree(root: TreeNodeSpec, summarizer: Summarizer, progress: bool = True) -> None:
    """Fill node.summary bottom-up: a parent is summarised from its children's summaries."""
    nodes = list(root.walk_post())
    for i, node in enumerate(nodes, 1):
        node.summary = summarizer.summarize(node)
        if progress:
            print(f"  [{i}/{len(nodes)}] {node.path}")


# ---------------------------------------------------------------- persistence
def _insert(session, spec: TreeNodeSpec, parent_id: int | None) -> None:
    row = TreeNode(
        doc_id=spec.doc_id,
        parent_id=parent_id,
        title=spec.title,
        summary=spec.summary,
        content=spec.content,
        level=spec.level,
        path=spec.path,
    )
    session.add(row)
    session.flush()  # assigns node_id, needed by the children
    spec.node_id = row.node_id
    for child in spec.children:
        _insert(session, child, row.node_id)


def persist(root: TreeNodeSpec) -> int:
    """Replace the stored tree of root.doc_id in one transaction. Returns the node count."""
    with rw_session() as session:
        # ON DELETE CASCADE on parent_id removes the whole subtree.
        session.execute(delete(TreeNode).where(TreeNode.doc_id == root.doc_id))
        _insert(session, root, None)
        session.commit()
    return sum(1 for _ in root.walk())


def show(doc_id: str | None = None) -> None:
    with rw_session() as session:
        stmt = select(TreeNode).order_by(TreeNode.doc_id, TreeNode.path)
        if doc_id:
            stmt = stmt.where(TreeNode.doc_id == doc_id)
        rows = session.scalars(stmt).all()
    for r in rows:
        print(f"{'  ' * r.level}{r.title}: {(r.summary or '')[:110]}")
    print(f"\n{len(rows)} nodes")


# ---------------------------------------------------------------- orchestration
def build_all(summarizer: Summarizer, which: str = "all") -> list[TreeNodeSpec]:
    roots = []
    if which in ("all", DICT_DOC):
        roots.append(load_dictionary_tree())
    if which in ("all", METRICS_DOC):
        roots.append(load_metrics_tree())
    for root in roots:
        print(f"Summarising {root.doc_id} ({sum(1 for _ in root.walk())} nodes)")
        summarize_tree(root, summarizer)
        count = persist(root)  # only now is the old tree replaced
        print(f"  stored {count} nodes for {root.doc_id}")
    return roots


def gateway_up(base_url: str) -> bool:
    try:
        return httpx.get(f"{base_url.rstrip('/')}/health", timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


def main() -> None:
    sys.stdout.reconfigure(errors="replace")  # Windows consoles choke on some Unicode
    configure_logging()
    ap = argparse.ArgumentParser(description="Build the vectorless tree index.")
    ap.add_argument("--no-llm", action="store_true", help="deterministic summaries, no gateway")
    ap.add_argument("--doc", choices=["all", DICT_DOC, METRICS_DOC], default="all")
    ap.add_argument("--show", action="store_true", help="print the stored tree and exit")
    args = ap.parse_args()

    if args.show:
        show(None if args.doc == "all" else args.doc)
        return

    if args.no_llm:
        build_all(OfflineSummarizer(), args.doc)
        return

    base_url = get_settings().env.gateway_url
    if not gateway_up(base_url):
        sys.exit(f"Gateway not reachable at {base_url}. Start it with: make gateway")
    summarizer = GatewaySummarizer(base_url)
    build_all(summarizer, args.doc)
    print(
        f"LLM summaries: {summarizer.llm_summaries}, cache hits: {summarizer.cache_hits}, "
        f"fallbacks: {summarizer.fallbacks}"
    )
    if summarizer.fallbacks:
        print("Some nodes used fallback summaries. Run the same command again to fill them in.")


if __name__ == "__main__":
    main()
