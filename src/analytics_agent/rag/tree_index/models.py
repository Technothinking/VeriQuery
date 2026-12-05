"""In-memory tree models for the tree index (Week 2, Days 3-4)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

# Node kinds whose summary is built from their children's summaries.
PARENT_KINDS = {"root", "domain", "table"}


@dataclass
class TreeNodeSpec:
    doc_id: str
    title: str
    level: int
    path: str
    kind: str  # root | domain | table | column | join_rules | usage_notes | metric
    content: str = ""
    summary: str = ""
    children: list[TreeNodeSpec] = field(default_factory=list)
    node_id: int | None = None  # filled in once the node is persisted

    def walk(self) -> Iterator[TreeNodeSpec]:
        """Pre-order: parent before children."""
        yield self
        for child in self.children:
            yield from child.walk()

    def walk_post(self) -> Iterator[TreeNodeSpec]:
        """Post-order: children before parent (the order summaries are written in)."""
        for child in self.children:
            yield from child.walk_post()
        yield self


@dataclass
class TreeHit:
    """One retrieved node, with provenance. role is 'leaf' (selected) or 'context' (ancestor)."""

    doc_id: str
    path: str
    title: str
    kind: str
    level: int
    summary: str
    content: str
    trail: list[str]
    role: str = "leaf"
    node_id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """Shape stored in AgentState.retrieved_context."""
        return {
            "source": "tree",
            "doc_id": self.doc_id,
            "path": self.path,
            "title": self.title,
            "kind": self.kind,
            "role": self.role,
            "summary": self.summary,
            "content": self.content,
            "trail": " > ".join(self.trail),
        }


@dataclass
class NavigationStep:
    path: str  # node whose children were considered
    chosen: list[str]  # paths of the children kept
    method: str  # llm | keyword | keyword_fallback | keyword_budget | auto


@dataclass
class NavigationResult:
    question: str
    hits: list[TreeHit] = field(default_factory=list)
    steps: list[NavigationStep] = field(default_factory=list)
    llm_calls: int = 0

    def paths(self, role: str | None = None) -> list[str]:
        return [h.path for h in self.hits if role is None or h.role == role]

    def to_dicts(self) -> list[dict[str, Any]]:
        return [h.to_dict() for h in self.hits]
