"""Human-in-the-loop gate. Stub until Week 4, Day 4."""

from analytics_agent.schemas.state import AgentState


def hitl_gate(state: AgentState) -> dict:
    return {"approval_required": False}
