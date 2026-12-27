"""SQL subgraph: generate -> validate -> execute, with bounded retries (plan section 6).

    generate -> validate --(policy violation)--> END (blocked)
                         --(fixable violation, attempts left)--> generate
                         -> execute --(policy error)--> END (blocked)
                                    --(error, attempts left)--> generate

The cost gate between validate and execute is added with human-in-the-loop (Week 4).
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from analytics_agent.agents.nodes.executor import make_executor
from analytics_agent.agents.nodes.refuse import is_blocked
from analytics_agent.agents.nodes.sql_generator import make_sql_generator
from analytics_agent.agents.nodes.sql_validator import make_validate_node
from analytics_agent.agents.tracking import Tracker, tracked
from analytics_agent.core.config import get_settings
from analytics_agent.gateway.client import GatewayClient
from analytics_agent.schemas.state import AgentState

# List fields with an `add` reducer. The parent must receive only the items added here.
APPEND_KEYS = ("sql_candidates", "results", "findings", "guardrail_events")


class SqlState(AgentState):
    sql_attempt: int  # attempts in this pass of the subgraph


def _attempts_left(state: SqlState) -> bool:
    return state["sql_attempt"] < get_settings().limits.max_sql_attempts


def after_validate(state: SqlState) -> str:
    if is_blocked(state):  # policy decision: no retry
        return END
    if state["validation"].passed:
        return "execute"
    return "generate" if _attempts_left(state) else END


def after_execute(state: SqlState) -> str:
    if is_blocked(state):
        return END
    failed = bool(state["results"] and state["results"][-1].error)
    return "generate" if failed and _attempts_left(state) else END


def build_sql_subgraph(client: GatewayClient, tracker: Tracker, overrides: dict | None = None):
    nodes = {
        "generate": make_sql_generator(client),
        "validate": make_validate_node(tracker),
        "execute": make_executor(tracker),
    }
    nodes.update({k: v for k, v in (overrides or {}).items() if k in nodes})

    graph = StateGraph(SqlState)
    for name, fn in nodes.items():
        graph.add_node(name, tracked(name, fn, tracker))
    graph.add_edge(START, "generate")
    graph.add_edge("generate", "validate")
    graph.add_conditional_edges("validate", after_validate, ["execute", "generate", END])
    graph.add_conditional_edges("execute", after_execute, ["generate", END])
    return graph.compile()


def make_sql_node(client: GatewayClient, tracker: Tracker, overrides: dict | None = None):
    """Wrap the subgraph as one parent node.

    Adding the compiled subgraph directly would append the parent's existing list items a
    second time through the `add` reducers, so only the new items are returned.
    """
    subgraph = build_sql_subgraph(client, tracker, overrides)

    def sql(state: AgentState) -> dict:
        out = subgraph.invoke({**state, "sql_attempt": 0, "validation": None})
        update = {k: out.get(k, [])[len(state.get(k, [])) :] for k in APPEND_KEYS}
        update["validation"] = out.get("validation")
        return update

    return sql
