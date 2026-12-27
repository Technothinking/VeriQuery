"""SQL generator node, `strong` tier (Week 3, Days 3 and 5).

On a retry inside one SQL pass, the previous SQL and what was wrong with it are appended to
the prompt (agents/sql_feedback.py).
"""

from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel, Field

from analytics_agent.agents.llm import ask_json, load_prompt
from analytics_agent.agents.sql_feedback import retry_section
from analytics_agent.core.errors import GatewayError
from analytics_agent.gateway.client import GatewayClient
from analytics_agent.schemas.sql import SQLCandidate


class SQLReply(BaseModel):
    sql: str = Field(min_length=1)
    rationale: str = ""
    tables_used: list[str] = Field(default_factory=list)


def build_user_prompt(state: dict) -> str:
    plan = state.get("plan")
    assumptions = "\n".join(f"- {a}" for a in plan.assumptions) if plan else ""
    context = "\n\n".join(
        f"### {h['path']}\n{h['content']}" for h in state.get("retrieved_context", [])
    )
    prompt = (
        f"Question: {state['clean_question']}\n\n"
        f"Assumptions:\n{assumptions or '(none)'}\n\n"
        f"Retrieved context:\n{context or '(nothing retrieved)'}"
    )
    retry = retry_section(state)
    return f"{prompt}\n\n{retry}" if retry else prompt


def make_sql_generator(client: GatewayClient) -> Callable[[dict], dict]:
    def sql_generator(state: dict) -> dict:
        attempt = state.get("sql_attempt", 0) + 1
        reply = ask_json(
            client,
            SQLReply,
            system=load_prompt("sql_generator"),
            user=build_user_prompt(state),
            tier="strong",
            caller="sql_generator",
            run_id=state["run_id"],
        )
        if reply is None:  # never invent SQL: fail the run instead
            raise GatewayError("the model did not return usable SQL")
        candidate = SQLCandidate(
            sql=reply.sql.strip().rstrip(";"),
            rationale=reply.rationale,
            tables_used=reply.tables_used,
            attempt=attempt,
        )
        return {"sql_candidates": [candidate], "sql_attempt": attempt}

    return sql_generator
