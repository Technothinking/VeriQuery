"""Structured logging (Week 1, Day 6).

    from analytics_agent.core.logging import configure_logging, get_logger, bind_run_context
    configure_logging()                  # once, at process start (API / CLI / gateway)
    log = get_logger(__name__)
    bind_run_context(run_id, user_id)    # every later log line in this context carries both
    log.info("sql_executed", query_id=qid, rows=12, exec_ms=34)

Output is JSON when json_logs=True or LOG_FORMAT=json, otherwise a readable console line.
Colours are off so Windows Command Prompt stays clean.
"""

from __future__ import annotations

import logging
import os

import structlog


def configure_logging(level: str | None = None, json_logs: bool | None = None) -> None:
    if level is None:
        from analytics_agent.core.config import get_settings

        level = get_settings().env.log_level
    if json_logs is None:
        json_logs = os.getenv("LOG_FORMAT", "console").lower() == "json"

    levelno = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(level=levelno, format="%(message)s", force=True)

    renderer = (
        structlog.processors.JSONRenderer()
        if json_logs
        else structlog.dev.ConsoleRenderer(colors=False)
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", key="timestamp"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(levelno),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,
    )


def get_logger(name: str | None = None):
    log = structlog.get_logger()
    return log.bind(logger=name) if name else log


def bind_run_context(run_id: str, user_id: str | None = None) -> None:
    values = {"run_id": run_id}
    if user_id:
        values["user_id"] = user_id
    structlog.contextvars.bind_contextvars(**values)


def clear_run_context() -> None:
    structlog.contextvars.clear_contextvars()
