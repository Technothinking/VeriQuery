"""Executor node. Stub (Week 3, Day 1); runs nothing until Day 5."""

from analytics_agent.core.ids import new_query_id
from analytics_agent.schemas.sql import QueryResult


def executor(state: dict) -> dict:
    return {"results": [QueryResult(query_id=new_query_id())]}
