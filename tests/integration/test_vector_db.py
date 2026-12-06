import hashlib
import math
import re

import pytest
from dotenv import load_dotenv
from sqlalchemy import text

from analytics_agent.core.config import embedding_dim
from analytics_agent.db.session import get_rw_engine
from analytics_agent.rag.vector import chunker
from analytics_agent.rag.vector.ingest import replace_chunks
from analytics_agent.rag.vector.store import VectorStore

pytestmark = [pytest.mark.week2, pytest.mark.integration]
load_dotenv()

SCOPE = ("test_vector/",)

NOTES = {
    "test_vector/dup.md": """---
title: Duplicate rows
topic: data_quality
tags: [duplicates, september]
applies_to: [order_items]
---
# Duplicate rows
## What happened
Every order item in one week of september was loaded twice, so item revenue doubled.
""",
    "test_vector/nulls.md": """---
title: Null averaging
topic: sql_pitfalls
tags: [null, avg]
applies_to: [repeat_purchase_rate_90d]
---
# Null averaging
## The problem
Average ignores null values so the repeat rate looks like ninety five percent.
""",
    "test_vector/pii.md": """---
title: Blocked columns
topic: access_policy
tags: [pii, email]
applies_to: [customers]
---
# Blocked columns
## What is blocked
Email and phone columns of customers are personal data and cannot be selected.
""",
}


class FakeEmbedder:
    """Hashed bag of words, normalised. Texts sharing words get a high cosine similarity."""

    def embed(self, texts, run_id=None):
        dim = embedding_dim()
        out = []
        for t in texts:
            v = [0.0] * dim
            for w in re.findall(r"[a-z0-9_]+", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % dim] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


@pytest.fixture(autouse=True)
def seeded():
    chunks = []
    for source, body in NOTES.items():
        chunks += chunker.parse_markdown(body, source, "analyst_note")
    replace_chunks(chunks, FakeEmbedder().embed([c.embed_text for c in chunks]), scopes=SCOPE)
    yield
    with get_rw_engine().begin() as conn:
        conn.execute(
            text("DELETE FROM app.knowledge_chunks WHERE starts_with(source, 'test_vector/')")
        )


def _search(q, **kw):
    return VectorStore(FakeEmbedder()).search(q, 3, source_prefix="test_vector/", **kw)


def test_best_match_ranks_first():
    hits = _search("item revenue doubled because rows were loaded twice")
    assert hits[0].source == "test_vector/dup.md"
    assert hits[0].score > hits[-1].score
    assert hits[0].metadata["topic"] == "data_quality"


def test_topic_filter():
    hits = _search("repeat rate", topic="sql_pitfalls")
    assert [h.source for h in hits] == ["test_vector/nulls.md"]


def test_tags_and_applies_to_filters():
    assert [h.source for h in _search("columns", tags=["pii", "zzz"])] == ["test_vector/pii.md"]
    assert [h.source for h in _search("columns", applies_to=["order_items"])] == [
        "test_vector/dup.md"
    ]
    assert _search("columns", tags=["does_not_exist"]) == []


def test_replace_is_scoped_and_idempotent():
    chunks = chunker.parse_markdown(
        NOTES["test_vector/dup.md"], "test_vector/dup.md", "analyst_note"
    )
    replace_chunks(chunks, FakeEmbedder().embed([c.embed_text for c in chunks]), scopes=SCOPE)
    with get_rw_engine().connect() as conn:
        n = conn.execute(
            text(
                "SELECT count(*) FROM app.knowledge_chunks WHERE starts_with(source, 'test_vector/')"
            )
        ).scalar()
    assert n == 1  # the other two test notes were replaced away
