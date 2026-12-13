"""Test doubles shared by unit and integration tests."""

import json
from types import SimpleNamespace

CLEAR = json.dumps({"intent": "data", "ambiguous": False, "clarifying_question": None})
SIMPLE = json.dumps({"question_type": "simple", "assumptions": []})
SQL = json.dumps(
    {
        "sql": "SELECT COUNT(*) AS orders FROM warehouse.orders LIMIT 1",
        "rationale": "count orders",
        "tables_used": ["orders"],
    }
)
HIT = {"source": "tree", "path": "data_dictionary/orders/orders", "content": "Table: orders"}


class FakeGateway:
    """Answers by `caller`. A list is consumed one reply per call; an exception is raised."""

    def __init__(self, intake=CLEAR, planner=SIMPLE, sql=SQL):
        self.replies = {"intake": intake, "planner": planner, "sql_generator": sql}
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
