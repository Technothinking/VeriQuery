import pytest

from analytics_agent.agents.sql_feedback import describe_error, describe_violation, retry_section
from analytics_agent.guardrails.sql_guard import is_policy_violation
from analytics_agent.schemas.sql import QueryResult, SQLCandidate, ValidationReport

pytestmark = pytest.mark.week3


@pytest.mark.parametrize(
    "violation",
    [
        "write_statement",
        "multiple_statements",
        "blocked_column:email",
        "whole_row_reference",
        "column_alias_list",
        "blocked_function:pg_sleep",
        "table_not_allowed:app.runs",
        "table_not_allowed:pg_user",
        "table_not_allowed:information_schema.tables",
    ],
)
def test_policy_violations_end_the_run(violation):
    assert is_policy_violation(violation)


@pytest.mark.parametrize(
    "violation",
    [
        "parse_error",
        "missing_limit",
        "invalid_limit",
        "limit_too_high",
        "cross_join",
        "natural_join",
        "select_star:customers",
        "table_function",
        "table_not_allowed:warehouse.sales",
        "table_not_allowed:runs",
        'explain_error:column "x" does not exist',
    ],
)
def test_fixable_violations_are_retried(violation):
    assert not is_policy_violation(violation)


def test_violation_descriptions_say_how_to_fix_it():
    assert "no LIMIT" in describe_violation("missing_limit")
    assert "customer_id" in describe_violation("select_star:customers")
    assert "email" not in describe_violation("select_star:customers")
    assert "warehouse.orders" in describe_violation("table_not_allowed:warehouse.sales")
    assert "planning" in describe_violation('explain_error:column "x" does not exist')


def test_error_description_adds_a_hint_for_known_codes():
    text = describe_error('42703 column "nope" does not exist')
    assert '"nope"' in text and "exact column names" in text
    assert "NULLIF" in describe_error("22012 division by zero")
    assert "too long" in describe_error("57014 canceling statement due to statement timeout")
    assert describe_error("99999 odd").endswith("odd")


def _state(**kw):
    base = {
        "sql_attempt": 1,
        "sql_candidates": [SQLCandidate(sql="SELECT 1 FROM warehouse.orders", rationale="r")],
        "validation": None,
        "results": [],
    }
    return {**base, **kw}


def test_no_retry_section_on_the_first_attempt():
    assert retry_section(_state(sql_attempt=0)) == ""
    assert retry_section({}) == ""


def test_retry_section_for_a_validator_rejection():
    report = ValidationReport(passed=False, violations=["missing_limit"])
    text = retry_section(_state(validation=report))
    assert "attempt 1" in text and "SELECT 1 FROM warehouse.orders" in text
    assert "no LIMIT" in text


def test_retry_section_for_a_database_error():
    result = QueryResult(query_id="q", error='42703 column "nope" does not exist')
    text = retry_section(_state(validation=ValidationReport(passed=True), results=[result]))
    assert '"nope"' in text and "attempt 1" in text


def test_retry_section_is_empty_when_the_query_worked():
    result = QueryResult(query_id="q", rows=[[1]], row_count=1)
    assert retry_section(_state(validation=ValidationReport(passed=True), results=[result])) == ""
