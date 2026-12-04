"""FastAPI dependencies (Week 1, Day 6)."""

from __future__ import annotations

from sqlalchemy import text

from analytics_agent.core.logging import get_logger
from analytics_agent.db.session import get_rw_engine

log = get_logger(__name__)


def database_check() -> bool:
    """True if the app database answers SELECT 1. Never raises.

    Plain `def` so FastAPI runs it in a worker thread (the engine is synchronous).
    Tests replace it with app.dependency_overrides[database_check].
    """
    try:
        with get_rw_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:  # connection refused, bad credentials, missing env var, ...
        log.warning("health_db_check_failed", error=type(exc).__name__)
        return False
