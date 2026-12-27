"""Read-only SQL execution (Week 3, Day 5).

Every generated query runs here as agent_ro: SELECT on approved tables only, a read-only
session and the role's statement_timeout. The validator has already checked the SQL, so this
is the second layer. Values are converted to JSON-friendly types (Decimal -> float, dates ->
ISO strings) so rows can sit in graph state, checkpoints and run_steps without surprises.
"""

from __future__ import annotations

import datetime as dt
import time
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Engine
from sqlalchemy.exc import DBAPIError

from analytics_agent.core.config import get_settings
from analytics_agent.core.errors import SQLExecutionError
from analytics_agent.core.ids import new_query_id
from analytics_agent.core.logging import get_logger
from analytics_agent.db.session import get_ro_engine
from analytics_agent.schemas.sql import QueryResult

log = get_logger(__name__)

# SQLSTATEs that mean "the database enforced an access rule". Retrying the same idea is
# pointless, so the executor treats them as a policy block, not as a fixable error.
POLICY_SQLSTATES = {"42501": "db_permission_denied", "25006": "db_read_only"}


def clean_value(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dt.datetime | dt.date | dt.time):
        return value.isoformat()
    if isinstance(value, dt.timedelta):
        return str(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, bytes | memoryview):
        return "<binary>"
    return value


def policy_rule(error: str | None) -> str | None:
    """Rule id if a QueryResult.error ("<sqlstate> <message>") is an access-rule error."""
    if not error:
        return None
    return POLICY_SQLSTATES.get(error.split(" ", 1)[0])


def _message(exc: DBAPIError) -> str:
    orig = exc.orig
    diag = getattr(orig, "diag", None)
    text = getattr(diag, "message_primary", None) or str(orig)
    return " ".join(text.split())[:500]


def run_query_on(
    engine: Engine, sql: str, *, query_id: str | None = None, row_cap: int | None = None
) -> QueryResult:
    """Run one query. A database error becomes QueryResult.error ("<sqlstate> <message>").

    If the database cannot be reached at all (no SQLSTATE), raise SQLExecutionError: asking
    the model to rewrite the SQL would not help.
    """
    qid = query_id or new_query_id()
    cap = row_cap or get_settings().limits.sql_row_cap
    started = time.perf_counter()
    try:
        with engine.connect() as conn:
            cursor = conn.execution_options(no_parameters=True).exec_driver_sql(sql)
            columns = list(cursor.keys())
            fetched = cursor.fetchmany(cap + 1)
    except DBAPIError as exc:
        exec_ms = int((time.perf_counter() - started) * 1000)
        sqlstate = getattr(exc.orig, "sqlstate", None)
        if not sqlstate:
            raise SQLExecutionError(
                "the database could not be reached", details={"error": type(exc.orig).__name__}
            ) from exc
        return QueryResult(query_id=qid, exec_ms=exec_ms, error=f"{sqlstate} {_message(exc)}")

    exec_ms = int((time.perf_counter() - started) * 1000)
    if len(fetched) > cap:  # the validator forces a LIMIT, so this should not happen
        log.warning("query_rows_truncated", query_id=qid, cap=cap)
        fetched = fetched[:cap]
    rows = [[clean_value(v) for v in row] for row in fetched]
    return QueryResult(
        query_id=qid, columns=columns, rows=rows, row_count=len(rows), exec_ms=exec_ms
    )


def run_query(sql: str, *, query_id: str | None = None, row_cap: int | None = None) -> QueryResult:
    """Run as agent_ro. This is the only function that executes generated SQL."""
    return run_query_on(get_ro_engine(), sql, query_id=query_id, row_cap=row_cap)
