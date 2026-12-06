"""Vector store retrieval (Week 2, Day 5).

Cosine search over app.knowledge_chunks (pgvector HNSW) with metadata filters taken from the
notes' front matter: topic, tags, applies_to, kind, source prefix. Hits are shaped like the
tree hits so the Day 6 retrieval router can merge them.

Run (gateway must be running):
    python -m analytics_agent.rag.vector.store "Why is my repeat rate 95%?" -k 3
    python -m analytics_agent.rag.vector.store "revenue doubled in September" --topic data_quality
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import text

from analytics_agent.core.logging import configure_logging, get_logger
from analytics_agent.db.session import get_rw_engine
from analytics_agent.rag.vector.embedder import CachedEmbedder, Embedder

log = get_logger(__name__)


@dataclass
class VectorHit:
    chunk_id: int
    source: str
    section_path: str
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)
    score: float = 0.0  # cosine similarity, 1.0 = identical direction

    def to_dict(self) -> dict[str, Any]:
        """Same keys as TreeHit.to_dict(), so retrieved_context can mix both."""
        return {
            "source": "vector",
            "doc_id": self.source,
            "path": f"{self.source}#{self.section_path}",
            "title": self.metadata.get("title") or self.section_path,
            "kind": self.metadata.get("kind", "analyst_note"),
            "role": "leaf",
            "summary": "",
            "content": self.content,
            "trail": self.section_path,
            "score": round(self.score, 4),
            "topic": self.metadata.get("topic"),
        }


def to_vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in vec) + "]"


_ARRAY_OVERLAP = (
    "EXISTS (SELECT 1 FROM jsonb_array_elements_text(metadata->'{key}') AS t(v) "
    "WHERE t.v = ANY(CAST(:{param} AS text[])))"
)


def build_query(
    vec: list[float],
    k: int,
    *,
    topic: str | None = None,
    tags: list[str] | None = None,
    applies_to: list[str] | None = None,
    kind: str | None = None,
    source_prefix: str | None = None,
) -> tuple[str, dict[str, Any]]:
    where = ["embedding IS NOT NULL"]
    params: dict[str, Any] = {"q": to_vector_literal(vec), "k": k}
    if topic:
        where.append("metadata->>'topic' = :topic")
        params["topic"] = topic
    if kind:
        where.append("metadata->>'kind' = :kind")
        params["kind"] = kind
    if tags:
        where.append(_ARRAY_OVERLAP.format(key="tags", param="tags"))
        params["tags"] = list(tags)
    if applies_to:
        where.append(_ARRAY_OVERLAP.format(key="applies_to", param="applies_to"))
        params["applies_to"] = list(applies_to)
    if source_prefix:
        where.append("starts_with(source, :source_prefix)")
        params["source_prefix"] = source_prefix
    sql = (
        "SELECT chunk_id, source, section_path, content, metadata, "
        "1 - (embedding <=> CAST(:q AS vector)) AS score "
        "FROM app.knowledge_chunks WHERE " + " AND ".join(where) + " "
        "ORDER BY embedding <=> CAST(:q AS vector) LIMIT :k"
    )
    return sql, params


class VectorStore:
    def __init__(self, embedder: Embedder | None = None):
        self.embedder = embedder or CachedEmbedder(caller="vector_search")

    def search_by_vector(self, vec: list[float], k: int = 5, **filters) -> list[VectorHit]:
        sql, params = build_query(vec, k, **filters)
        with get_rw_engine().connect() as conn:
            rows = conn.execute(text(sql), params).mappings().all()
        return [
            VectorHit(
                chunk_id=r["chunk_id"],
                source=r["source"],
                section_path=r["section_path"] or "",
                content=r["content"],
                metadata=r["metadata"] or {},
                score=float(r["score"]),
            )
            for r in rows
        ]

    def search(
        self, query: str, k: int = 5, *, run_id: str | None = None, **filters
    ) -> list[VectorHit]:
        vec = self.embedder.embed([query], run_id=run_id)[0]
        return self.search_by_vector(vec, k, **filters)

    def as_runnable(self):
        """LangChain Runnable. Input: a question string, or {"question", "k", filters...}."""
        from langchain_core.runnables import RunnableLambda  # lazy: optional `agent` extra

        def _run(inp):
            if isinstance(inp, str):
                return self.search(inp)
            args = dict(inp)
            return self.search(args.pop("question"), **args)

        return RunnableLambda(_run, name="vector_search")


def main() -> None:
    sys.stdout.reconfigure(errors="replace")
    configure_logging()
    ap = argparse.ArgumentParser(description="Search the vector store.")
    ap.add_argument("question")
    ap.add_argument("-k", type=int, default=5)
    ap.add_argument("--topic")
    ap.add_argument("--tags", help="comma separated, matches any")
    ap.add_argument("--applies-to", help="comma separated, matches any")
    ap.add_argument("--content", action="store_true", help="print full chunk text")
    args = ap.parse_args()

    store = VectorStore()
    hits = store.search(
        args.question,
        args.k,
        topic=args.topic,
        tags=args.tags.split(",") if args.tags else None,
        applies_to=args.applies_to.split(",") if args.applies_to else None,
    )
    print(f"\nQuestion: {args.question}\n")
    for h in hits:
        print(f"{h.score:.3f}  {h.source}  |  {h.section_path}")
        if args.content:
            print("\n".join("        " + line for line in h.content.splitlines()))
    if not hits:
        print("(no hits)")


if __name__ == "__main__":
    main()
