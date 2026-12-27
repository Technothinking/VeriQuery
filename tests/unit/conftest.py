import pytest

from analytics_agent.agents.nodes import sql_validator
from analytics_agent.core.ids import new_query_id
from analytics_agent.schemas.sql import QueryResult
from analytics_agent.tools import sql_tool


@pytest.fixture(autouse=True)
def _no_database_explain(monkeypatch):
    monkeypatch.setattr(sql_validator, "explain_cost", lambda sql: 1.0)


@pytest.fixture(autouse=True)
def _no_database_execution(monkeypatch):
    def fake_run_query(sql, *, query_id=None, **kwargs):
        return QueryResult(
            query_id=query_id or new_query_id(),
            columns=["n"],
            rows=[[1]],
            row_count=1,
            exec_ms=1,
        )

    monkeypatch.setattr(sql_tool, "run_query", fake_run_query)
