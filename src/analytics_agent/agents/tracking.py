"""Run and step records in app.runs / app.run_steps (Week 3, Day 1).

`tracked()` wraps a graph node so each execution writes one run_steps row. The tracker is
injected, so unit tests run the graph without a database.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Protocol

from langgraph.errors import GraphBubbleUp
from pydantic_core import to_jsonable_python
from sqlalchemy import func, select

from analytics_agent.core.logging import get_logger
from analytics_agent.db.models import ExecutedQuery, GatewayUsage, Run, RunStep
from analytics_agent.db.session import rw_session

log = get_logger(__name__)


def to_json(value: Any) -> Any:
    return to_jsonable_python(value, fallback=str)


class Tracker(Protocol):
    def create_run(self, run_id: str, user_id: str, question: str) -> None: ...

    def record_step(
        self, run_id: str, node: str, input: dict, output: dict, latency_ms: int
    ) -> None: ...

    def record_query(
        self,
        *,
        run_id: str,
        query_id: str,
        sql: str,
        validated: bool,
        validation_report: dict | None = None,
        row_count: int | None = None,
        exec_ms: int | None = None,
        estimated_cost: float | None = None,
        error: str | None = None,
    ) -> None: ...

    def finish_run(
        self,
        run_id: str,
        status: str,
        final_answer: Any = None,
        confidence: float | None = None,
    ) -> None: ...


class DbTracker:
    def create_run(self, run_id: str, user_id: str, question: str) -> None:
        # Not best-effort: steps and queries have a foreign key to this row.
        with rw_session() as session:
            session.add(Run(run_id=uuid.UUID(run_id), user_id=user_id, question=question))
            session.commit()

    def record_step(
        self, run_id: str, node: str, input: dict, output: dict, latency_ms: int
    ) -> None:
        """Best effort: a failed audit insert must not fail the run."""
        try:
            with rw_session() as session:
                session.add(
                    RunStep(
                        run_id=uuid.UUID(run_id),
                        node=node,
                        input=to_json(input),
                        output=to_json(output),
                        latency_ms=latency_ms,
                    )
                )
                session.commit()
        except Exception as exc:
            log.warning("run_step_log_failed", node=node, error=type(exc).__name__)

    def record_query(
        self,
        *,
        run_id: str,
        query_id: str,
        sql: str,
        validated: bool,
        validation_report: dict | None = None,
        row_count: int | None = None,
        exec_ms: int | None = None,
        estimated_cost: float | None = None,
        error: str | None = None,
    ) -> None:
        """Best effort, like steps: a failed audit insert must not fail the run."""
        try:
            with rw_session() as session:
                session.add(
                    ExecutedQuery(
                        query_id=uuid.UUID(query_id),
                        run_id=uuid.UUID(run_id),
                        sql=sql,
                        validated=validated,
                        validation_report=to_json(validation_report),
                        row_count=row_count,
                        exec_ms=exec_ms,
                        estimated_cost=estimated_cost,
                        error=error,
                    )
                )
                session.commit()
        except Exception as exc:
            log.warning("executed_query_log_failed", error=type(exc).__name__)

    def finish_run(
        self,
        run_id: str,
        status: str,
        final_answer: Any = None,
        confidence: float | None = None,
    ) -> None:
        rid = uuid.UUID(run_id)
        g = GatewayUsage
        totals = select(
            func.coalesce(func.sum(g.cost), 0),
            func.coalesce(
                func.sum(func.coalesce(g.tokens_in, 0) + func.coalesce(g.tokens_out, 0)), 0
            ),
        ).where(g.run_id == rid)
        with rw_session() as session:
            run = session.get(Run, rid)
            if run is None:
                log.warning("run_missing", run_id=run_id)
                return
            run.total_cost, run.total_tokens = session.execute(totals).one()
            run.status = status
            run.finished_at = datetime.now(UTC)
            run.confidence = confidence
            run.final_answer = to_json(final_answer)
            session.commit()


class NullTracker:
    def create_run(self, *args, **kwargs) -> None:
        pass

    def record_step(self, *args, **kwargs) -> None:
        pass

    def record_query(self, *args, **kwargs) -> None:
        pass

    def finish_run(self, *args, **kwargs) -> None:
        pass


def tracked(name: str, fn: Callable[[dict], dict], tracker: Tracker) -> Callable[[dict], dict]:
    def node(state):
        step_input = {
            "question": state.get("clean_question") or state.get("question"),
            "retry_count": state.get("retry_count", 0),
        }
        start = time.perf_counter()

        def record(output: dict) -> None:
            latency_ms = int((time.perf_counter() - start) * 1000)
            tracker.record_step(state["run_id"], name, step_input, output, latency_ms)

        try:
            update = fn(state) or {}
        except GraphBubbleUp:  # an interrupt (Week 4) is a pause, not an error
            raise
        except Exception as exc:
            record({"error": f"{type(exc).__name__}: {exc}"[:500]})
            raise
        record(update)
        return update

    return node
