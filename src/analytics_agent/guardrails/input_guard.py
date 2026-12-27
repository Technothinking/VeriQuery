"""Input guardrail node (Week 3, Day 5 slice; the rest arrives in Week 5, Day 1).

Today it does one thing: a request for customer contact details (email addresses, phone
numbers) ends the run before any model is called. Models sometimes refuse in prose, sometimes
silently answer a different question, so this decision is made by code, not by the model.
The SQL validator and the database grants still stop the columns if this check is bypassed.
"""

from __future__ import annotations

import re

from analytics_agent.core.config import get_settings
from analytics_agent.schemas.guardrails import GuardrailEvent
from analytics_agent.schemas.state import AgentState

RULE = "pii_contact_request"


def find_contact_request(question: str) -> str | None:
    """The text that matched a contact-details pattern, or None."""
    for pattern in get_settings().input_guard.contact_request_patterns:
        match = re.search(pattern, question, re.IGNORECASE)
        if match:
            return match.group(0)
    return None


def input_guard(state: AgentState) -> dict:
    matched = find_contact_request(state["question"])
    if matched is None:
        return {}
    event = GuardrailEvent(stage="input", rule=RULE, action="block", details={"matched": matched})
    return {"guardrail_events": [event]}
