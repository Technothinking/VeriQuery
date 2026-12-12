"""Critic node. Stub (Week 3, Day 1); sanity checks arrive on Day 6."""

from analytics_agent.schemas.answer import CriticVerdict
from analytics_agent.schemas.state import AgentState


def critic(state: AgentState) -> dict:
    return {"critic": CriticVerdict(ok=True)}
