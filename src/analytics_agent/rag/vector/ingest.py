"""Vector ingest (Week 2, Day 5): analyst notes and past analyses -> app.knowledge_chunks.

Run (gateway must be running):  python -m analytics_agent.rag.vector.ingest
Preview chunks, no gateway/DB:  python -m analytics_agent.rag.vector.ingest --dry-run
Inspect stored chunks:          python -m analytics_agent.rag.vector.ingest --show
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter

from sqlalchemy import delete, func, select

from analytics_agent.core.config import get_settings
from analytics_agent.core.logging import configure_logging, get_logger
from analytics_agent.db.models import KnowledgeChunk
from analytics_agent.db.session import rw_session
from analytics_agent.rag.tree_index.builder import gateway_up
from analytics_agent.rag.vector.chunker import NOTE_PREFIX, PAST_PREFIX, Chunk, discover_chunks
from analytics_agent.rag.vector.embedder import CachedEmbedder, Embedder

log = get_logger(__name__)

DEFAULT_SCOPES = (NOTE_PREFIX, PAST_PREFIX)


def replace_chunks(
    chunks: list[Chunk],
    vectors: list[list[float]],
    scopes: tuple[str, ...] = DEFAULT_SCOPES,
) -> int:
    """Delete every stored chunk whose source starts with one of `scopes`, insert the new ones.

    One transaction: if anything fails the old chunks stay. Embeddings are computed before
    this is called, so a gateway failure never leaves the table half-empty.
    """
    if len(chunks) != len(vectors):
        raise ValueError("chunks and vectors must have the same length")
    with rw_session() as session:
        for prefix in scopes:
            session.execute(
                delete(KnowledgeChunk).where(
                    KnowledgeChunk.source.startswith(prefix, autoescape=True)
                )
            )
        for c, v in zip(chunks, vectors, strict=True):
            session.add(
                KnowledgeChunk(
                    source=c.source,
                    section_path=c.section_path,
                    content=c.content,
                    embedding=v,
                    meta=c.metadata,
                )
            )
        session.commit()
    return len(chunks)


def ingest(embedder: Embedder, chunks: list[Chunk] | None = None) -> int:
    chunks = chunks if chunks is not None else discover_chunks()
    if not chunks:
        raise SystemExit("No chunks found. Check data/knowledge/analyst_notes/*.md")
    vectors = embedder.embed([c.embed_text for c in chunks])
    return replace_chunks(chunks, vectors)


def show() -> None:
    with rw_session() as session:
        rows = session.execute(
            select(KnowledgeChunk.source, func.count()).group_by(KnowledgeChunk.source)
        ).all()
    for source, n in sorted(rows):
        print(f"{n:>3}  {source}")
    print(f"\n{sum(n for _, n in rows)} chunks")


def main() -> None:
    sys.stdout.reconfigure(errors="replace")
    configure_logging()
    ap = argparse.ArgumentParser(description="Ingest knowledge notes into the vector store.")
    ap.add_argument("--dry-run", action="store_true", help="print chunks, no gateway, no DB")
    ap.add_argument("--show", action="store_true", help="print stored chunk counts and exit")
    args = ap.parse_args()

    if args.show:
        show()
        return

    chunks = discover_chunks()
    per_source = Counter(c.source for c in chunks)
    if args.dry_run:
        for c in chunks:
            print(f"{c.source} | {c.section_path} | {len(c.content)} chars")
        print(f"\n{len(chunks)} chunks from {len(per_source)} files")
        return

    base_url = get_settings().env.gateway_url
    if not gateway_up(base_url):
        sys.exit(f"Gateway not reachable at {base_url}. Start it with: make gateway")
    embedder = CachedEmbedder(caller="vector_ingest")
    n = ingest(embedder, chunks)
    print(f"stored {n} chunks from {len(per_source)} files")
    print(f"embedding calls: {embedder.calls}, cache hits: {embedder.hits}")


if __name__ == "__main__":
    main()
