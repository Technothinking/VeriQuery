"""Postgres checkpointer (Week 3, Day 1).

LangGraph saves the graph state after every step, keyed by thread_id (= run_id). This is what
lets a run pause for human approval and resume later (Week 4).

Create the tables once, after `alembic upgrade head` (safe to repeat):
    python -m analytics_agent.agents.checkpointer
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from dotenv import load_dotenv
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg.rows import dict_row

from analytics_agent.db.session import CONNECT_TIMEOUT_S

SCHEMA = "langgraph"

# Our Pydantic types that are stored inside checkpoints. LangGraph restores only allow-listed
# classes, so add any new state model here.
STATE_TYPES = [
    ("analytics_agent.schemas.plan", "Plan"),
    ("analytics_agent.schemas.plan", "SubTask"),
    ("analytics_agent.schemas.sql", "SQLCandidate"),
    ("analytics_agent.schemas.sql", "ValidationReport"),
    ("analytics_agent.schemas.sql", "QueryResult"),
    ("analytics_agent.schemas.answer", "CriticVerdict"),
    ("analytics_agent.schemas.answer", "Citation"),
    ("analytics_agent.schemas.answer", "FinalAnswer"),
    ("analytics_agent.schemas.guardrails", "GuardrailEvent"),
]


def make_serializer() -> JsonPlusSerializer:
    return JsonPlusSerializer(allowed_msgpack_modules=STATE_TYPES)


@contextmanager
def _saver(env_var: str) -> Iterator[PostgresSaver]:
    load_dotenv()
    dsn = os.environ[env_var].replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(
        dsn,
        autocommit=True,  # required by setup() (CREATE INDEX CONCURRENTLY)
        prepare_threshold=0,
        row_factory=dict_row,
        options=f"-c search_path={SCHEMA}",
        connect_timeout=CONNECT_TIMEOUT_S,
    ) as conn:
        yield PostgresSaver(conn, serde=make_serializer())


@contextmanager
def open_checkpointer() -> Iterator[PostgresSaver]:
    """Runtime checkpointer, connected as agent_rw."""
    with _saver("AGENT_RW_URL") as saver:
        yield saver


def setup_tables() -> None:
    """Create or upgrade LangGraph's tables. Needs DDL rights, so it uses DATABASE_URL."""
    with _saver("DATABASE_URL") as saver:
        saver.setup()


def main() -> None:
    setup_tables()
    print(f"checkpoint tables ready in schema '{SCHEMA}'")


if __name__ == "__main__":
    main()
