"""Test doubles shared by unit and integration tests."""

import json
from types import SimpleNamespace

CLEAR = json.dumps({"intent": "data", "ambiguous": False, "clarifying_question": None})
SIMPLE = json.dumps({"question_type": "simple", "assumptions": []})


class FakeGateway:
    """Answers by `caller`. A list is consumed one reply per call; an exception is raised."""

    def __init__(self, intake=CLEAR, planner=SIMPLE):
        self.replies = {"intake": intake, "planner": planner}
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append({"messages": messages, **kwargs})
        reply = self.replies[kwargs["caller"]]
        if isinstance(reply, list):
            reply = reply.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(content=reply)
