"""SQL generator node. Stub (Week 3, Day 1); the real prompt arrives on Day 3."""

from analytics_agent.schemas.sql import SQLCandidate


def sql_generator(state: dict) -> dict:
    attempt = state.get("sql_attempt", 0) + 1
    candidate = SQLCandidate(sql="SELECT 1 LIMIT 1", rationale="stub", attempt=attempt)
    return {"sql_candidates": [candidate], "sql_attempt": attempt}
