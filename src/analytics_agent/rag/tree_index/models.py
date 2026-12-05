"""In-memory tree node used by the tree index builder and navigator (Week 2, Day 3)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field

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
