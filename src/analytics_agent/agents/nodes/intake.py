"""Intake node. Stub (Week 3, Day 1); intent and ambiguity check arrive on Day 2."""

from analytics_agent.schemas.state import AgentState


def intake(state: AgentState) -> dict:
    return {
        "clean_question": state["question"].strip(),
        "needs_clarification": False,
        "clarifying_question": None,
    }
