"""Identifier helpers (Week 1, Day 6).

app.runs.run_id and app.executed_queries.query_id are UUID columns, so ids are UUID4
strings. Graph state carries them as plain str.
"""

from __future__ import annotations

import uuid


def new_run_id() -> str:
    return str(uuid.uuid4())


def new_query_id() -> str:
    return str(uuid.uuid4())


def is_valid_id(value: str) -> bool:
    try:
        uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        return False
    return True
