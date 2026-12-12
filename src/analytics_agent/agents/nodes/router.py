"""Planner for route_by_type: returns a Plan, using the `strong` tier (Week 3, Day 2).

Subtasks stay empty on the simple path; the deep planner fills them in Week 4.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, Field

from analytics_agent.agents.llm import ask_json, load_prompt
from analytics_agent.core.errors import GatewayError
from analytics_agent.core.logging import get_logger
from analytics_agent.gateway.client import GatewayClient
from analytics_agent.schemas.plan import Plan
from analytics_agent.schemas.state import AgentState

log = get_logger(__name__)


class PlannerReply(BaseModel):
    question_type: Literal["simple", "why", "compare"]
    assumptions: list[str] = Field(default_factory=list)


def rule_question_type(question: str) -> Literal["simple", "why", "compare"]:
    """Fallback when the model is unavailable."""
    q = question.lower()
    if re.search(r"\bwhy\b|\bwhat (caused|drove|explains)\b|\breason for\b", q):
        return "why"
    if re.search(r"\bcompare\b|\bvs\.?\b|\bversus\b", q):
        return "compare"
    return "simple"


def make_router(client: GatewayClient) -> Callable[[AgentState], dict]:
    def router(state: AgentState) -> dict:
        question = state["clean_question"]
        try:
            reply = ask_json(
                client,
                PlannerReply,
                system=load_prompt("planner"),
                user=f"Question: {question}",
                tier="strong",
                caller="planner",
                run_id=state["run_id"],
            )
        except GatewayError as exc:
            log.warning("planner_llm_failed", error=exc.code)
            reply = None
        if reply is None:
            return {"plan": Plan(question_type=rule_question_type(question))}
        return {"plan": Plan(question_type=reply.question_type, assumptions=reply.assumptions)}

    return router
