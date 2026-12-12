"""Persist node: close the run in app.runs."""

from collections.abc import Callable

from analytics_agent.agents.tracking import Tracker
from analytics_agent.schemas.state import AgentState


def make_persist(tracker: Tracker) -> Callable[[AgentState], dict]:
    def persist(state: AgentState) -> dict:
        answer = state.get("final_answer")
        tracker.finish_run(
            state["run_id"],
            status="completed",
            final_answer=answer,
            confidence=answer.confidence if answer else None,
        )
        return {}

    return persist
