import pytest
from langgraph.checkpoint.memory import InMemorySaver

from analytics_agent.agents.checkpointer import make_serializer
from analytics_agent.agents.graph import run_question
from analytics_agent.agents.tracking import NullTracker
from analytics_agent.schemas.answer import CriticVerdict
from analytics_agent.schemas.plan import Plan
from analytics_agent.schemas.sql import ValidationReport
from tests.fakes import FakeGateway, FakeRetriever

pytestmark = pytest.mark.week3

SIMPLE_PATH = [
    "input_guard", "intake", "retrieve", "router", "generate", "validate", "execute",
    "critic_check", "hitl_gate", "synthesizer", "output_guard", "persist",
]  # fmt: skip


class FakeTracker(NullTracker):
    def __init__(self):
        self.steps, self.finished = [], []

    def record_step(self, run_id, node, input, output, latency_ms):
        self.steps.append(node)

    def finish_run(self, run_id, status, final_answer=None, confidence=None):
        self.finished.append(status)


def run(**overrides):
    tracker = FakeTracker()
    state = run_question(
        "  how many orders?  ",
        "analyst_1",
        tracker=tracker,
        overrides=overrides,
        client=FakeGateway(),
        retriever=FakeRetriever(),
    )
    return state, tracker


def test_simple_path_runs_every_step_once():
    state, tracker = run()
    assert tracker.steps == SIMPLE_PATH
    assert tracker.finished == ["completed"]
    assert state["clean_question"] == "how many orders?"
    assert state["final_answer"] is not None
    assert len(state["sql_candidates"]) == len(state["results"]) == 1


def test_clarification_ends_early():
    state, tracker = run(
        intake=lambda s: {"needs_clarification": True, "clarifying_question": "Which period?"}
    )
    assert tracker.steps == ["input_guard", "intake"]
    assert tracker.finished == ["needs_clarification"]
    assert state["final_answer"] is None


def test_why_questions_take_the_deep_path():
    _, tracker = run(router=lambda s: {"plan": Plan(question_type="why")})
    assert "deep_planner" in tracker.steps and "aggregator" in tracker.steps
    assert "generate" not in tracker.steps


def test_invalid_sql_is_retried_three_times_and_never_executed():
    state, tracker = run(validate=lambda s: {"validation": ValidationReport(passed=False)})
    assert tracker.steps.count("generate") == 3
    assert "execute" not in tracker.steps
    assert [c.attempt for c in state["sql_candidates"]] == [1, 2, 3]


def test_critic_retry_does_not_duplicate_state_lists():
    def critic_once(state):
        if state["retry_count"] == 0:
            return {"critic": CriticVerdict(ok=False), "retry_count": 1}
        return {"critic": CriticVerdict(ok=True)}

    state, tracker = run(critic_check=critic_once)
    assert tracker.steps.count("generate") == 2
    assert len(state["sql_candidates"]) == 2 and len(state["results"]) == 2


def test_failed_node_marks_the_run_failed():
    def boom(state):
        raise RuntimeError("boom")

    tracker = FakeTracker()
    with pytest.raises(RuntimeError):
        run_question(
            "q", "analyst_1", tracker=tracker, overrides={"retrieve": boom}, client=FakeGateway()
        )
    assert tracker.finished == ["failed"] and tracker.steps[-1] == "retrieve"


def test_state_survives_a_checkpoint_round_trip():
    saver = InMemorySaver(serde=make_serializer())
    state = run_question(
        "q",
        "analyst_1",
        checkpointer=saver,
        tracker=NullTracker(),
        client=FakeGateway(),
        retriever=FakeRetriever(),
    )
    stored = saver.get_tuple({"configurable": {"thread_id": state["run_id"]}})
    restored = stored.checkpoint["channel_values"]
    assert restored["final_answer"] == state["final_answer"]
    assert restored["sql_candidates"] == state["sql_candidates"]
