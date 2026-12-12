"""Question-type node (route_by_type). Stub (Week 3, Day 1); the planner arrives on Day 2."""

from analytics_agent.schemas.plan import Plan
from analytics_agent.schemas.state import AgentState


def router(state: AgentState) -> dict:
    return {"plan": Plan(question_type="simple")}
