import pytest

from analytics_agent.agents.nodes import sql_validator


@pytest.fixture(autouse=True)
def _no_database_explain(monkeypatch):
    monkeypatch.setattr(sql_validator, "explain_cost", lambda sql: 1.0)
