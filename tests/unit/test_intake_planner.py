import json

import pytest

from analytics_agent.agents.llm import load_prompt, parse_json
from analytics_agent.agents.nodes.intake import IntakeDecision, make_intake
from analytics_agent.agents.nodes.router import make_router, rule_question_type
from analytics_agent.core.errors import GatewayError
from tests.fakes import CLEAR, FakeGateway

pytestmark = pytest.mark.week3

STATE = {"run_id": "r1", "question": "  How   are we doing? ", "clean_question": "Why the drop?"}


def reply(**kw):
    return json.dumps(kw)


def test_parse_json_accepts_fences_and_rejects_junk():
    assert parse_json(f"```json\n{CLEAR}\n```", IntakeDecision).intent == "data"
    assert parse_json("no json", IntakeDecision) is None
    assert parse_json('{"intent": "maybe"}', IntakeDecision) is None


def test_prompts_include_the_catalog():
    for name in ("intake", "planner"):
        text = load_prompt(name)
        assert "{catalog}" not in text and "net_revenue" in text and "orders(" in text


def test_clear_question_proceeds_on_the_fast_tier():
    client = FakeGateway()
    out = make_intake(client)(STATE)
    assert out["needs_clarification"] is False
    assert out["clean_question"] == "How are we doing?"
    call = client.calls[0]
    assert (call["tier"], call["caller"], call["run_id"]) == ("fast", "intake", "r1")


def test_ambiguous_question_asks():
    client = FakeGateway(
        intake=reply(intent="data", ambiguous=True, clarifying_question="Revenue or orders?")
    )
    out = make_intake(client)(STATE)
    assert out["needs_clarification"] and out["clarifying_question"] == "Revenue or orders?"


def test_off_topic_question_is_turned_back():
    client = FakeGateway(intake=reply(intent="off_topic", ambiguous=False))
    out = make_intake(client)(STATE)
    assert out["needs_clarification"] and "warehouse" in out["clarifying_question"]


def test_bad_json_is_retried_without_the_cache():
    client = FakeGateway(intake=["not json", CLEAR])
    assert make_intake(client)(STATE)["needs_clarification"] is False
    assert [c["bypass_cache"] for c in client.calls] == [False, True]


@pytest.mark.parametrize("broken", [GatewayError("down"), "still not json"])
def test_intake_carries_on_when_the_model_fails(broken):
    assert make_intake(FakeGateway(intake=broken))(STATE)["needs_clarification"] is False


def test_planner_returns_a_plan_from_the_strong_tier():
    client = FakeGateway(planner=reply(question_type="why", assumptions=["year is 2025"]))
    plan = make_router(client)(STATE)["plan"]
    assert plan.question_type == "why" and plan.assumptions == ["year is 2025"]
    assert client.calls[0]["tier"] == "strong"


def test_planner_falls_back_to_rules():
    plan = make_router(FakeGateway(planner=GatewayError("down")))(STATE)["plan"]
    assert plan.question_type == "why"


@pytest.mark.parametrize(
    "question,expected",
    [
        ("Why did repeat purchases drop in Q3?", "why"),
        ("Compare web and mobile revenue", "compare"),
        ("How many orders in Q3?", "simple"),
    ],
)
def test_rules(question, expected):
    assert rule_question_type(question) == expected
