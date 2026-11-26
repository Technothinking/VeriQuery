"""Database engines. The SQL executor tool must only ever use the read-only engine."""

from __future__ import annotations

import os
from functools import lru_cache

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

load_dotenv()


@lru_cache
def get_rw_engine() -> Engine:
    """agent_rw: app schema only (runs, steps, memory, gateway usage, eval)."""
    return create_engine(os.environ["AGENT_RW_URL"], pool_pre_ping=True)


@lru_cache
def get_ro_engine() -> Engine:
    """agent_ro: SELECT on approved warehouse tables only. Used by the executor."""
    return create_engine(os.environ["AGENT_RO_URL"], pool_pre_ping=True)


def rw_session() -> Session:
    return sessionmaker(get_rw_engine(), expire_on_commit=False)()
