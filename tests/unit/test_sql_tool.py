import datetime as dt
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy.exc import OperationalError, ProgrammingError

from analytics_agent.core.errors import SQLExecutionError
from analytics_agent.tools import sql_tool

pytestmark = pytest.mark.week3


class Orig(Exception):
    def __init__(self, message, sqlstate):
        super().__init__(message)
        self.sqlstate = sqlstate


class FakeCursor:
    def __init__(self, columns, rows):
        self._columns, self._rows = columns, rows

    def keys(self):
        return self._columns

    def fetchmany(self, n):
        return self._rows[:n]


class FakeConn:
    def __init__(self, outcome):
        self.outcome = outcome

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execution_options(self, **kwargs):
        return self

    def exec_driver_sql(self, sql):
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class FakeEngine:
    def __init__(self, outcome):
        self.outcome = outcome

    def connect(self):
        return FakeConn(self.outcome)


def test_clean_value_makes_json_friendly_types():
    uid = UUID("12345678-1234-5678-1234-567812345678")
    assert sql_tool.clean_value(Decimal("2.50")) == 2.5
    assert sql_tool.clean_value(dt.date(2025, 7, 1)) == "2025-07-01"
    assert sql_tool.clean_value(dt.datetime(2025, 7, 1, 8, 30)) == "2025-07-01T08:30:00"
    assert sql_tool.clean_value(uid) == str(uid)
    assert sql_tool.clean_value(7) == 7 and sql_tool.clean_value(None) is None


def test_rows_are_cleaned_and_capped():
    rows = [(Decimal("1.50"), dt.date(2025, 1, 2)), (2, None), (3, None), (4, None)]
    engine = FakeEngine(FakeCursor(["a", "b"], rows))
    res = sql_tool.run_query_on(engine, "SELECT 1", query_id="q1", row_cap=3)
    assert res.query_id == "q1" and res.error is None and res.columns == ["a", "b"]
    assert res.rows == [[1.5, "2025-01-02"], [2, None], [3, None]]
    assert res.row_count == 3


def test_database_error_becomes_an_error_result():
    exc = ProgrammingError("SELECT x", None, Orig('column "x" does not exist\nLINE 1', "42703"))
    res = sql_tool.run_query_on(FakeEngine(exc), "SELECT x")
    assert res.error.startswith('42703 column "x" does not exist')
    assert "\n" not in res.error and res.rows == [] and res.row_count == 0


def test_unreachable_database_raises_instead_of_retrying_the_model():
    exc = OperationalError("SELECT 1", None, Orig("connection refused", None))
    with pytest.raises(SQLExecutionError):
        sql_tool.run_query_on(FakeEngine(exc), "SELECT 1")


def test_policy_rule():
    assert sql_tool.policy_rule("42501 permission denied for table customers") == (
        "db_permission_denied"
    )
    assert sql_tool.policy_rule("25006 cannot execute DELETE in a read-only transaction") == (
        "db_read_only"
    )
    assert sql_tool.policy_rule("42703 column does not exist") is None
    assert sql_tool.policy_rule(None) is None
