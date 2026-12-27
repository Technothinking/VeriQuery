import pytest

from analytics_agent.agents.llm import load_prompt
from analytics_agent.agents.nodes.retrieve import make_retrieve
from analytics_agent.agents.nodes.sql_generator import make_sql_generator
from analytics_agent.core.errors import GatewayError
from analytics_agent.schemas.plan import Plan
from tests.fakes import HIT, FakeGateway, FakeRetriever

pytestmark = pytest.mark.week3

STATE = {
    "run_id": "r1",
    "clean_question": "How many orders in Q3?",
    "plan": Plan(question_type="simple", assumptions=["year is 2025"]),
    "retrieved_context": [HIT],
}


def test_retrieve_uses_both_sources():
    retriever = FakeRetriever()
    assert make_retrieve(retriever)(STATE) == {"retrieved_context": [HIT]}
    assert retriever.calls[0]["route"] == "both" and retriever.calls[0]["run_id"] == "r1"


def test_generator_sends_context_and_assumptions():
    client = FakeGateway()
    out = make_sql_generator(client)(STATE)
    call = client.calls[0]
    assert (call["tier"], call["caller"], call["run_id"]) == ("strong", "sql_generator", "r1")
    user = call["messages"][1]["content"]
    assert "year is 2025" in user and "Table: orders" in user
    assert out["sql_attempt"] == 1 and out["sql_candidates"][0].tables_used == ["orders"]


def test_multiline_sql_is_parsed_and_semicolon_removed():
    reply = '{"sql": "SELECT 1\nFROM warehouse.orders\nLIMIT 1;", "rationale": "r"}'
    out = make_sql_generator(FakeGateway(sql=reply))(STATE)
    assert out["sql_candidates"][0].sql == "SELECT 1\nFROM warehouse.orders\nLIMIT 1"


def test_unusable_reply_fails_instead_of_inventing_sql():
    with pytest.raises(GatewayError):
        make_sql_generator(FakeGateway(sql="no json"))(STATE)


def test_prompt_forbids_silently_substituting_blocked_columns():
    text = load_prompt("sql_generator")
    assert "customers.email" in text and "Never" in text and "substitute" in text
