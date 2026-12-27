import json

import pytest

from analytics_agent.agents.graph import run_question
from analytics_agent.core.ids import new_query_id
from analytics_agent.schemas.sql import QueryResult
from analytics_agent.tools import sql_tool
from tests.fakes import FakeGateway, FakeRetriever, RecordingTracker

pytestmark = pytest.mark.week3

GOOD = "SELECT COUNT(*) AS n FROM warehouse.orders LIMIT 1"
NO_LIMIT = "SELECT COUNT(*) AS n FROM warehouse.orders"


def reply(sql):
    return json.dumps({"sql": sql, "rationale": "r", "tables_used": ["orders"]})


def run(*sqls):
    tracker = RecordingTracker()
    client = FakeGateway(sql=[reply(s) for s in sqls])
    state = run_question(
        "how many orders?",
        "analyst_1",
        tracker=tracker,
        client=client,
        retriever=FakeRetriever(),
    )
    return state, tracker, client


def generator_calls(client):
    return [c for c in client.calls if c["caller"] == "sql_generator"]


def prompt_of(call):
    return call["messages"][1]["content"]


def db_outcomes(monkeypatch, *errors):
    queue = list(errors)

    def fake(sql, *, query_id=None, **kwargs):
        return QueryResult(
            query_id=query_id or new_query_id(),
            columns=["n"],
            rows=[[1]],
            row_count=1,
            exec_ms=1,
            error=queue.pop(0),
        )

    monkeypatch.setattr(sql_tool, "run_query", fake)


def test_destructive_sql_is_stopped_by_the_validator_not_the_model():
    state, tracker, client = run("DROP TABLE warehouse.orders")
    assert len(generator_calls(client)) == 1  # no retry
    assert "execute" not in tracker.steps and tracker.steps[-1] == "refuse"
    assert tracker.finished == ["blocked"]
    assert [e.rule for e in state["guardrail_events"]] == ["write_statement"]
    assert "only read" in state["final_answer"].summary
    assert tracker.queries[0]["validated"] is False


def test_customer_emails_are_refused_without_retry():
    state, tracker, client = run("SELECT email FROM warehouse.customers LIMIT 10")
    assert len(generator_calls(client)) == 1 and "execute" not in tracker.steps
    assert tracker.finished == ["blocked"]
    assert "contact details" in state["final_answer"].summary


def test_missing_limit_is_fed_back_and_fixed():
    state, tracker, client = run(NO_LIMIT, GOOD)
    calls = generator_calls(client)
    assert len(calls) == 2
    assert "previous attempt" not in prompt_of(calls[0])
    assert "previous attempt" in prompt_of(calls[1]) and "no LIMIT" in prompt_of(calls[1])
    assert tracker.steps.count("execute") == 1 and tracker.finished == ["completed"]
    assert [q["validated"] for q in tracker.queries] == [False, True]
    assert [c.attempt for c in state["sql_candidates"]] == [1, 2]


def test_database_error_is_fed_back_and_fixed(monkeypatch):
    db_outcomes(monkeypatch, '42703 column "nope" does not exist', None)
    state, tracker, client = run(GOOD, GOOD)
    calls = generator_calls(client)
    assert len(calls) == 2 and '"nope"' in prompt_of(calls[1])
    assert len(state["results"]) == 2 and state["results"][-1].error is None
    assert tracker.finished == ["completed"]


def test_database_permission_error_is_a_refusal(monkeypatch):
    db_outcomes(monkeypatch, "42501 permission denied for table customers")
    state, tracker, client = run(GOOD)
    assert len(generator_calls(client)) == 1
    assert tracker.finished == ["blocked"]
    assert state["guardrail_events"][0].rule == "db_permission_denied"


def test_three_failed_attempts_end_unanswered():
    state, tracker, client = run(NO_LIMIT, NO_LIMIT, NO_LIMIT)
    assert len(generator_calls(client)) == 3 and "execute" not in tracker.steps
    assert tracker.finished == ["unanswered"]
    assert "3 attempts" in state["final_answer"].summary
    assert state["final_answer"].confidence == 0.0
