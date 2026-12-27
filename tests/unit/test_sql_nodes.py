import pytest

from analytics_agent.agents.nodes.executor import make_executor
from analytics_agent.agents.nodes.sql_validator import make_validate_node
from analytics_agent.schemas.sql import QueryResult, SQLCandidate, ValidationReport
from analytics_agent.tools import sql_tool
from tests.fakes import RecordingTracker

pytestmark = pytest.mark.week3


def _state(sql, **kw):
    return {"run_id": "r1", "sql_candidates": [SQLCandidate(sql=sql, rationale="r")], **kw}


def _failing(error):
    def fake(sql, *, query_id=None, **kwargs):
        return QueryResult(query_id=query_id, error=error)

    return fake


def test_executor_runs_and_records_the_query():
    tracker = RecordingTracker()
    state = _state("SELECT 1 LIMIT 1", validation=ValidationReport(passed=True, estimated_cost=5.0))
    out = make_executor(tracker)(state)
    result = out["results"][0]
    assert result.error is None and "guardrail_events" not in out
    logged = tracker.queries[0]
    assert logged["query_id"] == result.query_id and logged["validated"] is True
    assert logged["sql"] == "SELECT 1 LIMIT 1" and logged["estimated_cost"] == 5.0


def test_ordinary_database_error_is_recorded_but_not_a_block(monkeypatch):
    monkeypatch.setattr(sql_tool, "run_query", _failing('42703 column "x" does not exist'))
    tracker = RecordingTracker()
    out = make_executor(tracker)(
        _state("SELECT x LIMIT 1", validation=ValidationReport(passed=True))
    )
    assert out["results"][0].error and "guardrail_events" not in out
    assert tracker.queries[0]["error"].startswith("42703")


def test_database_permission_error_is_a_block(monkeypatch):
    monkeypatch.setattr(sql_tool, "run_query", _failing("42501 permission denied for table x"))
    out = make_executor(RecordingTracker())(
        _state("SELECT 1 LIMIT 1", validation=ValidationReport(passed=True))
    )
    event = out["guardrail_events"][0]
    assert (event.stage, event.rule, event.action) == ("sql", "db_permission_denied", "block")


def test_policy_violation_is_logged_and_becomes_a_block():
    tracker = RecordingTracker()
    out = make_validate_node(tracker)(_state("SELECT email FROM warehouse.customers LIMIT 5"))
    assert out["validation"].passed is False
    assert [e.rule for e in out["guardrail_events"]] == ["blocked_column:email"]
    assert tracker.queries[0]["validated"] is False
    assert "blocked_column:email" in tracker.queries[0]["error"]


def test_fixable_violation_is_logged_but_not_a_block():
    tracker = RecordingTracker()
    out = make_validate_node(tracker)(_state("SELECT COUNT(*) FROM warehouse.orders"))
    assert out["validation"].violations == ["missing_limit"]
    assert "guardrail_events" not in out and len(tracker.queries) == 1


def test_passing_query_is_not_logged_by_the_validator():
    tracker = RecordingTracker()
    out = make_validate_node(tracker)(_state("SELECT COUNT(*) FROM warehouse.orders LIMIT 1"))
    assert out["validation"].passed and tracker.queries == []
