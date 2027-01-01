import pytest

from analytics_agent.agents.nodes.critic import CONTROL_SQL, make_critic
from analytics_agent.agents.sql_feedback import retry_section
from analytics_agent.core.config import get_settings
from analytics_agent.guardrails.sql_guard import check_sql
from analytics_agent.schemas.sql import QueryResult, SQLCandidate
from tests.fakes import RecordingTracker

pytestmark = pytest.mark.week3

ORDERS = "SELECT COUNT(*) AS orders FROM warehouse.orders LIMIT 1"
ITEMS = (
    "SELECT SUM(i.quantity * i.unit_price) AS revenue FROM warehouse.order_items i "
    "JOIN warehouse.orders o ON o.order_id = i.order_id "
    "WHERE o.order_ts >= '{start}' AND o.order_ts < '{end}' LIMIT 1"
)


def control(sql, *, query_id=None):
    return QueryResult(
        query_id=query_id, columns=["week", "ratio"], rows=[["2025-09-08", 2.0]], row_count=1
    )


def check(sql, columns, rows, retry_count=0):
    state = {
        "run_id": "r1",
        "retry_count": retry_count,
        "sql_candidates": [SQLCandidate(sql=sql, rationale="r")],
        "results": [QueryResult(query_id="q", columns=columns, rows=rows, row_count=len(rows))],
    }
    return make_critic(RecordingTracker(), control)(state)


def test_clean_result_passes():
    out = check(ORDERS, ["orders"], [[100]])
    assert out["critic"].ok and out["critic"].issues == [] and "retry_count" not in out


def test_empty_result_is_retried_only_once():
    first = check(ORDERS, ["orders"], [])
    assert not first["critic"].ok and first["retry_count"] == 1
    second = check(ORDERS, ["orders"], [], retry_count=1)
    assert second["critic"].ok and second["critic"].issues == ["empty_result"]


def test_join_fanout_is_detected():
    sql = (
        "SELECT SUM(o.total_amount) AS revenue FROM warehouse.orders o "
        "JOIN warehouse.order_items i ON i.order_id = o.order_id LIMIT 1"
    )
    assert "join_fanout" in check(sql, ["revenue"], [[5.0]])["critic"].issues


def test_implausible_rate():
    out = check(ORDERS, ["cohort_size", "repeat_rate"], [[500, 0.95]])
    assert out["critic"].issues == ["implausible_value"] and not out["critic"].ok


def test_small_sample_is_a_caveat_not_a_retry():
    out = check(ORDERS, ["cohort_size", "repeat_rate"], [[12, 0.4]])
    assert out["critic"].ok and out["critic"].issues == ["small_sample"]


@pytest.mark.parametrize(
    "start,end,flagged",
    [("2025-07-01", "2025-10-01", True), ("2025-04-01", "2025-07-01", False)],
)
def test_duplicated_week(start, end, flagged):
    out = check(ITEMS.format(start=start, end=end), ["revenue"], [[10.0]])
    assert ("total_mismatch" in out["critic"].issues) is flagged


def test_adjusted_week_is_not_flagged():
    sql = ITEMS.format(start="2025-07-01", end="2025-10-01").replace(
        "SUM(i.quantity * i.unit_price)",
        "SUM(i.quantity * i.unit_price * CASE WHEN o.order_ts >= '2025-09-08' "
        "AND o.order_ts < '2025-09-15' THEN 0.5 ELSE 1 END)",
    )
    assert check(sql, ["revenue"], [[10.0]])["critic"].issues == []


def test_control_query_passes_the_validator():
    assert check_sql(CONTROL_SQL, get_settings().sql_policy) == []


def test_critic_suggestion_reaches_the_retry_prompt():
    verdict = check(ORDERS, ["orders"], [])["critic"]
    text = retry_section(
        {
            "critic": verdict,
            "sql_attempt": 0,
            "sql_candidates": [SQLCandidate(sql=ORDERS, rationale="r")],
        }
    )
    assert "sanity check" in text and ORDERS in text


def test_distinct_deduplication_is_rejected():
    sql = (
        "SELECT SUM(d.quantity * d.unit_price) AS revenue FROM (SELECT DISTINCT order_id, "
        "product_id, quantity, unit_price FROM warehouse.order_items) d LIMIT 1"
    )
    out = check(sql, ["revenue"], [[10.0]])
    assert not out["critic"].ok and out["critic"].issues == ["total_mismatch"]
    assert "DISTINCT" in out["critic"].suggestion
