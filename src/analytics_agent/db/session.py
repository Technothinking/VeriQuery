"""Database engines. The SQL executor tool must only ever use the read-only engine."""

from __future__ import annotations

import os
from functools import lru_cache

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

load_dotenv()

# Seconds to wait when opening a connection. Without it an unreachable database blocks for
# the OS default (20s or more on Windows), which would make /health hang instead of
# reporting "degraded". Query time is limited separately by agent_ro's statement_timeout.
CONNECT_TIMEOUT_S = int(os.getenv("DB_CONNECT_TIMEOUT_S", "3"))


def _connect_args() -> dict:
    return {"connect_timeout": CONNECT_TIMEOUT_S}


@lru_cache
def get_rw_engine() -> Engine:
    """agent_rw: app schema only (runs, steps, memory, gateway usage, eval)."""
    return create_engine(
        os.environ["AGENT_RW_URL"], pool_pre_ping=True, connect_args=_connect_args()
    )


@lru_cache
def get_ro_engine() -> Engine:
    """agent_ro: SELECT on approved warehouse tables only. Used by the executor."""
    return create_engine(
        os.environ["AGENT_RO_URL"], pool_pre_ping=True, connect_args=_connect_args()
    )


def rw_session() -> Session:
    return sessionmaker(get_rw_engine(), expire_on_commit=False)()
