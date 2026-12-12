"""Intake node: intent and ambiguity check on the `fast` tier (Week 3, Day 2)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel

from analytics_agent.agents.llm import ask_json, load_prompt
from analytics_agent.agents.nodes.clarify import OFF_TOPIC_REPLY, clarification, proceed
from analytics_agent.core.errors import GatewayError
from analytics_agent.core.logging import get_logger
from analytics_agent.gateway.client import GatewayClient
from analytics_agent.schemas.state import AgentState

log = get_logger(__name__)


class IntakeDecision(BaseModel):
    intent: Literal["data", "off_topic"]
    ambiguous: bool
    clarifying_question: str | None = None


def make_intake(client: GatewayClient) -> Callable[[AgentState], dict]:
    def intake(state: AgentState) -> dict:
        question = " ".join(state["question"].split())
        try:
            decision = ask_json(
                client,
                IntakeDecision,
                system=load_prompt("intake"),
                user=f"Question: {question}",
                tier="fast",
                caller="intake",
                run_id=state["run_id"],
            )
        except GatewayError as exc:
            log.warning("intake_llm_failed", error=exc.code)
            decision = None
        # If the check is unavailable, carry on: it must not block a good question.
        if decision is None:
            return proceed(question)
        if decision.intent == "off_topic":
            return clarification(question, OFF_TOPIC_REPLY)
        if decision.ambiguous:
            return clarification(question, decision.clarifying_question)
        return proceed(question)

    return intake
