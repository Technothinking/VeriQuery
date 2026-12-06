import pytest

from analytics_agent.gateway.client import GatewayClient  # noqa: F401  (import check)
from analytics_agent.rag.vector import store
from analytics_agent.rag.vector.embedder import CachedEmbedder

pytestmark = pytest.mark.week2


def test_build_query_without_filters():
    sql, params = store.build_query([0.5, 0.25], 3)
    assert "embedding IS NOT NULL" in sql and "LIMIT :k" in sql
    assert "<=>" in sql and "topic" not in sql
    assert params == {"q": "[0.5,0.25]", "k": 3}


def test_build_query_with_all_filters():
    sql, params = store.build_query(
        [1.0], 5, topic="data_quality", tags=["a", "b"], applies_to=["orders"],
        kind="analyst_note", source_prefix="analyst_notes/",
    )  # fmt: skip
    assert "metadata->>'topic' = :topic" in sql
    assert "metadata->>'kind' = :kind" in sql
    assert "metadata->'tags'" in sql and "metadata->'applies_to'" in sql
    assert "starts_with(source, :source_prefix)" in sql
    assert params["tags"] == ["a", "b"] and params["topic"] == "data_quality"


def test_hit_to_dict_matches_tree_hit_keys():
    hit = store.VectorHit(
        7, "analyst_notes/x.md", "T > S", "body", {"title": "T", "topic": "t"}, 0.91234
    )
    d = hit.to_dict()
    assert d["source"] == "vector" and d["role"] == "leaf" and d["score"] == 0.9123
    assert d["path"] == "analyst_notes/x.md#T > S" and d["trail"] == "T > S"
    for key in ("doc_id", "title", "kind", "summary", "content"):
        assert key in d


class FakeClient:
    def __init__(self):
        self.calls = []

    def embed(self, texts, caller=None, run_id=None):
        self.calls.append(list(texts))
        from types import SimpleNamespace

        return SimpleNamespace(embeddings=[[float(len(t)), 1.0] for t in texts])


def test_cached_embedder_batches_and_caches(tmp_path):
    fake = FakeClient()
    emb = CachedEmbedder(fake, model="m", dim=2, cache_path=tmp_path / "c.json", batch_size=2)
    out = emb.embed(["a", "bb", "ccc"])
    assert out == [[1.0, 1.0], [2.0, 1.0], [3.0, 1.0]]
    assert [len(c) for c in fake.calls] == [2, 1]

    again = emb.embed(["a", "ccc"])
    assert again == [[1.0, 1.0], [3.0, 1.0]] and len(fake.calls) == 2

    reloaded = CachedEmbedder(
        FakeClient(), model="m", dim=2, cache_path=tmp_path / "c.json", batch_size=2
    )
    assert reloaded.embed(["bb"]) == [[2.0, 1.0]] and reloaded.client.calls == []

    other_model = CachedEmbedder(
        FakeClient(), model="other", dim=2, cache_path=tmp_path / "c.json", batch_size=2
    )
    other_model.embed(["bb"])
    assert len(other_model.client.calls) == 1  # the model is part of the cache key
