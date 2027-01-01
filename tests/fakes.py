"""Test doubles shared by unit and integration tests."""

import json
from types import SimpleNamespace

from analytics_agent.agents.tracking import NullTracker

CLEAR = json.dumps({"intent": "data", "ambiguous": False, "clarifying_question": None})
SIMPLE = json.dumps({"question_type": "simple", "assumptions": []})
SQL = json.dumps(
    {
        "sql": "SELECT COUNT(*) AS orders FROM warehouse.orders LIMIT 1",
        "rationale": "count orders",
        "tables_used": ["orders"],
    }
)
SUMMARY = json.dumps({"summary": "The result is [c1]."})
HIT = {"source": "tree", "path": "data_dictionary/orders/orders", "content": "Table: orders"}


class FakeGateway:
    """Answers by `caller`. A list is consumed one reply per call; an exception is raised."""

    def __init__(self, intake=CLEAR, planner=SIMPLE, sql=SQL, synthesizer=SUMMARY):
        self.replies = {
            "intake": intake,
            "planner": planner,
            "sql_generator": sql,
            "synthesizer": synthesizer,
        }
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append({"messages": messages, **kwargs})
        reply = self.replies[kwargs["caller"]]
        if isinstance(reply, list):
            reply = reply.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(content=reply)


class FakeRetriever:
    def __init__(self):
        self.calls = []

    def retrieve(self, question, run_id=None, route=None):
        self.calls.append({"question": question, "run_id": run_id, "route": route})
        return SimpleNamespace(to_context=lambda: [HIT])


class RecordingTracker(NullTracker):
    """Remembers step names, logged queries and the final run status."""

    def __init__(self):
        self.steps, self.queries, self.finished = [], [], []

    def record_step(self, run_id, node, input, output, latency_ms):
        self.steps.append(node)

    def record_query(self, **kwargs):
        self.queries.append(kwargs)

    def finish_run(self, run_id, status, final_answer=None, confidence=None):
        self.finished.append(status)
