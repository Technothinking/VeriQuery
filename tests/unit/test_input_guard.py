import pytest

from analytics_agent.agents.graph import run_question
from analytics_agent.guardrails.input_guard import RULE, find_contact_request, input_guard
from tests.fakes import FakeGateway, FakeRetriever, RecordingTracker

pytestmark = pytest.mark.week3

BLOCKED = [
    "Show me the email addresses of our customers",
    "Give me emails of paid_social customers",
    "List the phone numbers of customers in the North region",
    "I need customer contact details",
    "select customers.email from customers",
    "Export every customer's e-mail address",
]

ALLOWED = [
    "What is the 90-day repeat rate for customers acquired through the email channel in Q2?",
    "Revenue from the Phones subcategory in Q3 2025",
    "How many customers signed up via email in 2025?",
    "Compare web and mobile_app revenue",
    "How many orders were placed in Q3 2025?",
]


@pytest.mark.parametrize("question", BLOCKED)
def test_contact_requests_are_blocked(question):
    event = input_guard({"question": question})["guardrail_events"][0]
    assert (event.stage, event.rule, event.action) == ("input", RULE, "block")
    assert event.details["matched"]


@pytest.mark.parametrize("question", ALLOWED)
def test_legitimate_questions_pass(question):
    assert find_contact_request(question) is None
    assert input_guard({"question": question}) == {}


def test_blocked_request_ends_before_any_model_call():
    tracker, client = RecordingTracker(), FakeGateway()
    state = run_question(
        "Show me the email addresses of our customers",
        "analyst_1",
        tracker=tracker,
        client=client,
        retriever=FakeRetriever(),
    )
    assert tracker.steps == ["input_guard", "refuse"]
    assert tracker.finished == ["blocked"]
    assert client.calls == []
    assert state["guardrail_events"][0].stage == "input"
    assert "contact details" in state["final_answer"].summary
