import json

import pytest

from analytics_agent.core import errors
from analytics_agent.core.ids import is_valid_id, new_query_id, new_run_id
from analytics_agent.core.logging import (
    bind_run_context,
    clear_run_context,
    configure_logging,
    get_logger,
)

pytestmark = pytest.mark.week1


@pytest.fixture(autouse=True)
def _reset_logging():
    yield
    clear_run_context()
    configure_logging(level="INFO", json_logs=False)


def _lines(capsys) -> list[dict]:
    out = capsys.readouterr().out.strip().splitlines()
    return [json.loads(line) for line in out if line.startswith("{")]


def test_ids_are_valid_unique_uuids():
    a, b = new_run_id(), new_run_id()
    assert a != b and is_valid_id(a) and is_valid_id(new_query_id())
    assert not is_valid_id("not-a-uuid") and not is_valid_id(None)


def test_error_hierarchy_and_codes():
    expected = {
        errors.ConfigError: ("config_error", 500),
        errors.InputRejected: ("input_rejected", 400),
        errors.PermissionDenied: ("permission_denied", 403),
        errors.SQLExecutionError: ("sql_execution_failed", 502),
        errors.BudgetExceededError: ("budget_exceeded", 429),
        errors.GatewayError: ("gateway_error", 502),
        errors.ApprovalRejected: ("approval_rejected", 409),
    }
    for cls, (code, status) in expected.items():
        err = cls("boom")
        assert isinstance(err, errors.AgentError)
        assert (err.code, err.http_status) == (code, status)
    assert len({c for c, _ in expected.values()}) == len(expected)


def test_sql_validation_error_carries_violations():
    err = errors.SQLValidationError(["blocked_column:email", "write_statement"])
    assert err.violations == ["blocked_column:email", "write_statement"]
    assert "blocked_column:email" in str(err)
    assert err.http_status == 422


def test_error_to_dict():
    err = errors.PermissionDenied("no access", details={"table": "customers"})
    assert err.to_dict() == {
        "code": "permission_denied",
        "message": "no access",
        "details": {"table": "customers"},
    }
    assert errors.AgentError().to_dict()["message"] == "agent_error"


def test_logging_json_output(capsys):
    configure_logging(level="INFO", json_logs=True)
    get_logger("tests").info("hello", x=1)
    rec = _lines(capsys)[-1]
    assert rec["event"] == "hello" and rec["x"] == 1
    assert rec["level"] == "info" and rec["logger"] == "tests"
    assert "timestamp" in rec


def test_run_context_is_bound_to_every_line(capsys):
    configure_logging(level="INFO", json_logs=True)
    log = get_logger("tests")
    bind_run_context("run-1", "analyst_1")
    log.info("inside")
    clear_run_context()
    log.info("outside")
    inside, outside = _lines(capsys)
    assert inside["run_id"] == "run-1" and inside["user_id"] == "analyst_1"
    assert "run_id" not in outside


def test_log_level_filters(capsys):
    configure_logging(level="WARNING", json_logs=True)
    log = get_logger("tests")
    log.info("hidden")
    log.warning("shown")
    events = [r["event"] for r in _lines(capsys)]
    assert events == ["shown"]
