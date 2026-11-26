import pytest

from analytics_agent.core.config import embedding_dim
from analytics_agent.db.models import Base, KnowledgeChunk

pytestmark = pytest.mark.week1

EXPECTED = {
    "users", "runs", "run_steps", "executed_queries", "guardrail_events", "approvals",
    "memory_items", "knowledge_chunks", "tree_nodes", "gateway_usage",
    "eval_cases", "eval_runs", "eval_results",
}  # fmt: skip


def test_all_app_tables_defined():
    assert {t.name for t in Base.metadata.tables.values()} == EXPECTED
    assert all(t.schema == "app" for t in Base.metadata.tables.values())


def test_metadata_column_is_mapped_as_meta():
    assert "metadata" in KnowledgeChunk.__table__.c
    assert hasattr(KnowledgeChunk, "meta")


def test_embedding_dim_comes_from_config():
    assert KnowledgeChunk.__table__.c.embedding.type.dim == embedding_dim()
