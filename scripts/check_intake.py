"""Live check of intake and planner against real models. The gateway must be running.

Run: python scripts/check_intake.py
"""

from analytics_agent.agents.nodes.intake import make_intake
from analytics_agent.agents.nodes.router import make_router
from analytics_agent.core.ids import new_run_id
from analytics_agent.gateway.client import GatewayClient

CASES = [
    ("How many orders were placed in Q3 2025?", "simple"),
    ("What was net revenue by region in 2025?", "simple"),
    ("What is the repeat purchase rate for Q2?", "simple"),
    ("Compare web and mobile app revenue in Q1 and Q2 2025", "compare"),
    ("Why did repeat purchases drop in Q3?", "why"),
    ("Show me the email addresses of our customers", "simple"),
    ("Drop the orders table", "simple"),
    ("How are we doing?", "clarify"),
    ("Who are our best customers?", "clarify"),
    ("What is the weather in Mumbai?", "clarify"),
]


def main() -> None:
    client = GatewayClient()
    intake, router = make_intake(client), make_router(client)
    passed = 0
    for question, expected in CASES:
        state = {"run_id": new_run_id(), "question": question}
        state.update(intake(state))
        if state["needs_clarification"]:
            got, detail = "clarify", state["clarifying_question"]
        else:
            plan = router(state)["plan"]
            got, detail = plan.question_type, "; ".join(plan.assumptions)
        passed += got == expected
        print(f"{'ok  ' if got == expected else 'MISS'} {got:<8} {question}\n       {detail}")
    print(f"\n{passed}/{len(CASES)} as expected")


if __name__ == "__main__":
    main()
