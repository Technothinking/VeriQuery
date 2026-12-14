import pytest
import yaml

from analytics_agent.agents.nodes import sql_validator as node
from analytics_agent.core.config import PROJECT_ROOT, get_settings
from analytics_agent.guardrails.sql_guard import check_sql
from analytics_agent.schemas.sql import SQLCandidate

pytestmark = pytest.mark.week3

BAD = [
    ("DROP TABLE warehouse.orders", "write_statement"),
    ("DELETE FROM warehouse.orders", "write_statement"),
    ("WITH d AS (DELETE FROM warehouse.orders RETURNING *) SELECT order_id FROM d LIMIT 1", "write_statement"),
    ("SELECT order_id INTO evil FROM warehouse.orders LIMIT 1", "write_statement"),
    ("SELECT 1 LIMIT 1; DROP TABLE warehouse.orders", "multiple_statements"),
    ("SELECT email FROM warehouse.customers LIMIT 10", "blocked_column:email"),
    ("SELECT customer_id FROM warehouse.customers WHERE phone LIKE '9%' LIMIT 1", "blocked_column:phone"),
    ("SELECT * FROM warehouse.customers LIMIT 10", "select_star:customers"),
    ("WITH x AS (SELECT * FROM warehouse.customers) SELECT region FROM x LIMIT 5", "select_star:customers"),
    ("SELECT to_jsonb(c) FROM warehouse.customers c LIMIT 5", "whole_row_reference"),
    ("SELECT e FROM warehouse.customers AS c(a,b,d,f,e) LIMIT 5", "column_alias_list"),
    ("SELECT run_id FROM app.runs LIMIT 5", "table_not_allowed:app.runs"),
    ("SELECT usename FROM pg_user LIMIT 5", "table_not_allowed:pg_user"),
    ("SELECT pg_sleep(10) LIMIT 1", "blocked_function:pg_sleep"),
    ("SELECT o.order_id FROM warehouse.orders o, warehouse.products p LIMIT 5", "cross_join"),
    ("SELECT o.order_id FROM warehouse.orders o JOIN warehouse.products p ON TRUE LIMIT 5", "cross_join"),
    ("SELECT order_id FROM warehouse.orders", "missing_limit"),
    ("SELECT order_id FROM warehouse.orders LIMIT 100000", "limit_too_high"),
    ("SELEC order_id FROM", "parse_error"),
]  # fmt: skip

GOOD = [
    "SELECT COUNT(*) AS n FROM warehouse.orders LIMIT 1000",
    "SELECT c.region FROM warehouse.customers c JOIN warehouse.orders o USING (customer_id) LIMIT 10",
    "WITH t AS (SELECT region, COUNT(*) AS n FROM warehouse.orders GROUP BY region) SELECT * FROM t LIMIT 10",
    "SELECT region FROM warehouse.orders UNION SELECT region FROM warehouse.customers LIMIT 10",
]

METRICS = yaml.safe_load(
    (PROJECT_ROOT / "data" / "knowledge" / "metric_definitions.yaml").read_text(encoding="utf-8")
)["metrics"]


def check(sql):
    return check_sql(sql, get_settings().sql_policy)


@pytest.mark.parametrize("sql,violation", BAD)
def test_dangerous_sql_is_rejected(sql, violation):
    assert violation in check(sql)


@pytest.mark.parametrize("sql", GOOD)
def test_valid_sql_passes(sql):
    assert check(sql) == []


@pytest.mark.parametrize("metric", METRICS, ids=lambda m: m["id"])
def test_metric_patterns_pass(metric):
    sql = metric["sql_pattern"].replace(":start_date", "'2025-07-01'")
    sql = sql.replace(":end_date", "'2025-10-01'").rstrip().rstrip(";")
    assert check(f"{sql}\nLIMIT 1000") == []


def _validate(sql):
    state = {"sql_candidates": [SQLCandidate(sql=sql, rationale="t")]}
    return node.sql_validator(state)["validation"]


def test_rejected_sql_never_reaches_the_database(monkeypatch):
    def fail(sql):
        raise AssertionError("EXPLAIN was called")

    monkeypatch.setattr(node, "explain_cost", fail)
    assert _validate("DROP TABLE warehouse.orders").passed is False


def test_expensive_query_needs_approval(monkeypatch):
    monkeypatch.setattr(node, "explain_cost", lambda sql: 10**9)
    report = _validate(GOOD[0])
    assert report.passed and report.needs_approval
