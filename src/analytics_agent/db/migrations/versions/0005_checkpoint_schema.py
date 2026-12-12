"""schema for the LangGraph checkpointer

Revision ID: 0005
Revises: 0004

LangGraph's tables live in their own schema, so `app` keeps exactly the tables of plan
section 4. The tables themselves are created by `agents/checkpointer.py` (run as the admin
user); the default privileges below give agent_rw access to them as they are created.
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

STATEMENTS = [
    "CREATE SCHEMA IF NOT EXISTS langgraph",
    "GRANT USAGE ON SCHEMA langgraph TO agent_rw",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA langgraph "
    "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO agent_rw",
]


def upgrade() -> None:
    for stmt in STATEMENTS:
        op.execute(stmt)


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS langgraph CASCADE")
