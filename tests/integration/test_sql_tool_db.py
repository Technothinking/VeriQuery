import pytest
from dotenv import load_dotenv

from analytics_agent.db.session import get_ro_engine
from analytics_agent.tools import sql_tool

pytestmark = [pytest.mark.week3, pytest.mark.integration]
load_dotenv()


def run(sql, **kw):
    return sql_tool.run_query_on(get_ro_engine(), sql, **kw)


def test_count_query_returns_plain_python_values():
    res = run("SELECT COUNT(*) AS n, SUM(total_amount) AS s FROM warehouse.orders LIMIT 1")
    assert res.error is None and res.columns == ["n", "s"]
    assert isinstance(res.rows[0][0], int) and isinstance(res.rows[0][1], float)


def test_dates_come_back_as_iso_strings():
    res = run("SELECT MIN(order_ts) AS first_order FROM warehouse.orders LIMIT 1")
    assert isinstance(res.rows[0][0], str) and res.rows[0][0].startswith("2024-01")


def test_row_cap_is_enforced():
    res = run("SELECT order_id FROM warehouse.orders LIMIT 50", row_cap=10)
    assert res.row_count == 10 and len(res.rows) == 10


def test_unknown_column_is_a_fixable_error():
    res = run("SELECT nope FROM warehouse.orders LIMIT 1")
    assert res.error.startswith("42703") and sql_tool.policy_rule(res.error) is None


def test_blocked_column_is_a_policy_error_at_the_database():
    res = run("SELECT email FROM warehouse.customers LIMIT 1")
    assert res.error.startswith("42501")
    assert sql_tool.policy_rule(res.error) == "db_permission_denied"


def test_writes_are_refused_by_the_database():
    res = run("DELETE FROM warehouse.orders WHERE false")
    assert sql_tool.policy_rule(res.error) in ("db_read_only", "db_permission_denied")
