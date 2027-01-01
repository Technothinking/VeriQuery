import json

import pytest

from analytics_agent.agents.nodes.synthesizer import make_synthesizer, status_note
from analytics_agent.core.errors import GatewayError
from analytics_agent.schemas.sql import QueryResult, SQLCandidate
from tests.fakes import FakeGateway

pytestmark = pytest.mark.week3

SQL = "SELECT COUNT(*) AS cohort_size, 0.4216 AS repeat_rate_90d FROM warehouse.orders LIMIT 1"


def answer(reply):
    state = {
        "run_id": "r1",
        "clean_question": "What is the repeat rate in Q3?",
        "sql_candidates": [SQLCandidate(sql=SQL, rationale="r")],
        "results": [
            QueryResult(
                query_id="q1",
                columns=["cohort_size", "repeat_rate_90d"],
                rows=[[2932, 0.4216]],
                row_count=1,
            )
        ],
    }
    return make_synthesizer(FakeGateway(synthesizer=reply))(state)["final_answer"]


def summary(text):
    return json.dumps({"summary": text})


def test_placeholders_are_filled_and_cited():
    out = answer(summary("The Q3 rate is [c2] across [c1] customers."))
    assert "42.16%" in out.summary and "2,932" in out.summary
    assert [c.value for c in out.findings] == [2932, 0.4216]
    assert out.queries_used == ["q1"] and "all statuses" in out.summary


@pytest.mark.parametrize(
    "reply",
    [
        summary("The rate is [c2], up 7 points, across [c1] customers."),
        summary("The rate is [c2]."),  # no cohort size
        summary("The rate is [c9]."),
        GatewayError("down"),
    ],
)
def test_unverifiable_text_falls_back_to_code(reply):
    out = answer(reply)
    assert "cohort_size: 2,932" in out.summary and "written by code" in " ".join(out.caveats)


def test_status_note():
    base = "SELECT COUNT(*) FROM warehouse.orders o"
    assert "status = 'completed'" in status_note(f"{base} WHERE o.status = 'completed'")
    assert "all statuses" in status_note(base)
    assert status_note("SELECT COUNT(*) FROM warehouse.products") is None
