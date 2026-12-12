"""Synthesizer node. Stub (Week 3, Day 1); v1 arrives on Day 6."""

from analytics_agent.schemas.answer import FinalAnswer
from analytics_agent.schemas.state import AgentState


def synthesizer(state: AgentState) -> dict:
    answer = FinalAnswer(summary="Stub answer: no analysis has been run yet.", confidence=0.0)
    return {"final_answer": answer}
