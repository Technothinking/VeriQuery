"""vector and metadata indexes

Revision ID: 0004
Revises: 0003

HNSW supports up to 2000 dimensions; the configured dimension (768) is well below that.
Cosine distance matches the `<=>` operator used by rag/vector/store.py.
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

STATEMENTS = [
    "CREATE INDEX ix_knowledge_chunks_embedding ON app.knowledge_chunks "
    "USING hnsw (embedding vector_cosine_ops)",
    "CREATE INDEX ix_memory_items_embedding ON app.memory_items "
    "USING hnsw (embedding vector_cosine_ops)",
    "CREATE INDEX ix_knowledge_chunks_metadata ON app.knowledge_chunks "
    "USING gin (metadata jsonb_path_ops)",
]


def upgrade() -> None:
    for stmt in STATEMENTS:
        op.execute(stmt)


def downgrade() -> None:
    for name in (
        "ix_knowledge_chunks_metadata",
        "ix_memory_items_embedding",
        "ix_knowledge_chunks_embedding",
    ):
        op.execute(f"DROP INDEX IF EXISTS app.{name}")
