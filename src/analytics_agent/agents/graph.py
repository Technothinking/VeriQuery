"""Top-level LangGraph workflow (plan section 6). Intake, planner, retrieval, SQL generation,
validation and execution are real; the critic and synthesizer are now real too.

Run (database and gateway must be up):
    python -m analytics_agent.agents.graph "How many orders were placed in Q3 2025?"
"""

from __future__ import annotations

import argparse
import sys

from langgraph.graph import END, START, StateGraph

from analytics_agent.agents.nodes.aggregator import aggregator
from analytics_agent.agents.nodes.critic import make_critic
from analytics_agent.agents.nodes.hitl_gate import hitl_gate
from analytics_agent.agents.nodes.intake import make_intake
from analytics_agent.agents.nodes.persist import make_persist
from analytics_agent.agents.nodes.refuse import is_blocked, make_refuse, sql_outcome
from analytics_agent.agents.nodes.retrieve import LazyRetriever, make_retrieve
from analytics_agent.agents.nodes.router import make_router
from analytics_agent.agents.nodes.synthesizer import make_synthesizer
from analytics_agent.agents.sql_subgraph import make_sql_node
from analytics_agent.agents.tracking import DbTracker, NullTracker, Tracker, tracked
from analytics_agent.core.config import get_settings
from analytics_agent.core.ids import new_run_id
from analytics_agent.core.logging import configure_logging
from analytics_agent.gateway.client import GatewayClient
from analytics_agent.guardrails.input_guard import input_guard
from analytics_agent.guardrails.output_guard import output_guard
from analytics_agent.schemas.state import AgentState


def initial_state(run_id: str, user_id: str, question: str) -> AgentState:
    return AgentState(
        run_id=run_id,
        user_id=user_id,
        question=question,
        clean_question="",
        needs_clarification=False,
        clarifying_question=None,
        retrieved_context=[],
        plan=None,
        sql_candidates=[],
        validation=None,
        results=[],
        critic=None,
        findings=[],
        approval_required=False,
        approval_status="none",
        guardrail_events=[],
        retry_count=0,
        final_answer=None,
        cost_so_far=0.0,
    )


# ---------------------------------------------------------------- routing
def after_intake(state: AgentState) -> str:
    return END if state["needs_clarification"] else "retrieve"


def after_input_guard(state: AgentState) -> str:
    """A blocked request ends with a refusal before any model is called."""
    return "refuse" if is_blocked(state) else "intake"


def route_by_type(state: AgentState) -> str:
    plan = state["plan"]
    return "deep_planner" if plan and plan.question_type == "why" else "sql"


def after_sql(state: AgentState) -> str:
    """A blocked or failed SQL step ends the run with a refusal instead of an answer."""
    return "critic_check" if sql_outcome(state) == "ok" else "refuse"


def after_critic(state: AgentState) -> str:
    verdict = state["critic"]
    # retry_count counts critic failures; the critic node increments it (Day 6).
    if verdict and not verdict.ok and state["retry_count"] < get_settings().limits.max_sql_attempts:
        return "sql"
    return "hitl_gate"


def deep_planner(state: AgentState) -> dict:
    """Stub until Week 4: the planner and parallel sub-agents."""
    return {}


# ---------------------------------------------------------------- build
def build_graph(
    checkpointer=None,
    tracker: Tracker | None = None,
    overrides: dict | None = None,
    client: GatewayClient | None = None,
    retriever=None,
):
    """`overrides` swaps node functions by name; `client` is the gateway (both for tests)."""
    client = client or GatewayClient()
    retriever = retriever or LazyRetriever(client)
    tracker = tracker or NullTracker()
    overrides = overrides or {}
    # A node name must differ from every state key, hence "critic_check".
    nodes = {
        "input_guard": input_guard,
        "intake": make_intake(client),
        "retrieve": make_retrieve(retriever),
        "router": make_router(client),
        "deep_planner": deep_planner,
        "aggregator": aggregator,
        "critic_check": make_critic(tracker),
        "refuse": make_refuse(tracker),
        "hitl_gate": hitl_gate,
        "synthesizer": make_synthesizer(client),
        "output_guard": output_guard,
        "persist": make_persist(tracker),
    }
    nodes.update({k: v for k, v in overrides.items() if k in nodes})

    graph = StateGraph(AgentState)
    for name, fn in nodes.items():
        graph.add_node(name, tracked(name, fn, tracker))
    graph.add_node("sql", make_sql_node(client, tracker, overrides))  # its inner steps are tracked

    graph.add_edge(START, "input_guard")
    graph.add_conditional_edges("input_guard", after_input_guard, ["intake", "refuse"])
    graph.add_conditional_edges("intake", after_intake, ["retrieve", END])
    graph.add_edge("retrieve", "router")
    graph.add_conditional_edges("router", route_by_type, ["sql", "deep_planner"])
    graph.add_edge("deep_planner", "aggregator")
    graph.add_edge("aggregator", "critic_check")
    graph.add_conditional_edges("sql", after_sql, ["critic_check", "refuse"])
    graph.add_conditional_edges("critic_check", after_critic, ["sql", "hitl_gate"])
    graph.add_edge("refuse", END)  # the refuse node finishes the run itself
    graph.add_edge("hitl_gate", "synthesizer")
    graph.add_edge("synthesizer", "output_guard")
    graph.add_edge("output_guard", "persist")
    graph.add_edge("persist", END)
    return graph.compile(checkpointer=checkpointer)


# ---------------------------------------------------------------- run
def run_question(
    question: str,
    user_id: str,
    *,
    checkpointer=None,
    tracker: Tracker | None = None,
    overrides: dict | None = None,
    client: GatewayClient | None = None,
    retriever=None,
) -> AgentState:
    """One question, one run. The run_id is also the checkpoint thread_id."""
    tracker = tracker or DbTracker()
    run_id = new_run_id()
    tracker.create_run(run_id, user_id, question)
    app = build_graph(checkpointer, tracker, overrides, client, retriever)
    try:
        state = app.invoke(
            initial_state(run_id, user_id, question),
            {"configurable": {"thread_id": run_id}},
        )
    except Exception:
        tracker.finish_run(run_id, status="failed")
        raise
    if state["needs_clarification"]:  # this path ends before the persist node
        tracker.finish_run(run_id, status="needs_clarification")
    return state


def main() -> None:
    from analytics_agent.agents.checkpointer import open_checkpointer
    from analytics_agent.rag.tree_index.builder import gateway_up

    sys.stdout.reconfigure(errors="replace")
    configure_logging()
    ap = argparse.ArgumentParser(description="Run one question through the agent graph.")
    ap.add_argument("question")
    ap.add_argument("--user", default="analyst_1")
    args = ap.parse_args()

    client = GatewayClient()
    if not gateway_up(client.base_url):
        sys.exit(f"Gateway not reachable at {client.base_url}. Start it with: make gateway")

    with open_checkpointer() as saver:
        state = run_question(args.question, args.user, checkpointer=saver, client=client)

    print(f"\nrun_id: {state['run_id']}")
    if state["needs_clarification"]:
        print(f"clarify: {state['clarifying_question']}")
        return
    plan = state["plan"]
    if plan is not None:  # None when the input guardrail stopped the run
        print(f"type: {plan.question_type}")
        for assumption in plan.assumptions:
            print(f"assumption: {assumption}")
    for candidate in state["sql_candidates"]:
        print(f"sql (attempt {candidate.attempt}):\n{candidate.sql}")
    report = state["validation"]
    if report:
        print(
            f"validation: passed={report.passed} cost={report.estimated_cost} "
            f"needs_approval={report.needs_approval} violations={report.violations}"
        )
    for event in state["guardrail_events"]:
        print(f"guardrail: {event.stage}/{event.rule} -> {event.action}")
    for result in state["results"]:
        if result.error:
            print(f"result: ERROR {result.error}")
            continue
        print(f"result: {result.row_count} rows in {result.exec_ms} ms, columns={result.columns}")
        for row in result.rows[:5]:
            print(f"  {row}")
    answer = state["final_answer"]
    print(f"\nanswer: {answer.summary}")
    for caveat in answer.caveats:
        print(f"caveat: {caveat}")
    print(f"confidence: {answer.confidence}")
    for finding in answer.findings[:10]:
        print(f"cite: {finding.claim} = {finding.value} (query {finding.query_id[:8]})")
    if answer.queries_used:
        print(f"SQL behind this answer:\n{state['sql_candidates'][-1].sql}")


if __name__ == "__main__":
    main()
