"""Retrieve node: schema, metric definitions and notes for the SQL generator (Week 3, Day 3)."""

from __future__ import annotations

from collections.abc import Callable

from analytics_agent.gateway.client import GatewayClient
from analytics_agent.rag.router import RetrievalRouter
from analytics_agent.rag.tree_index.navigator import LLMChooser, TreeNavigator
from analytics_agent.rag.vector.embedder import CachedEmbedder
from analytics_agent.rag.vector.store import VectorStore
from analytics_agent.schemas.state import AgentState

CONTEXT_LIMIT = 10


class LazyRetriever:
    """Builds the real router on first use, so building the graph needs no database."""

    def __init__(self, client: GatewayClient):
        self.client = client
        self._router: RetrievalRouter | None = None

    def retrieve(self, question: str, run_id: str | None = None, route: str | None = None):
        if self._router is None:
            self._router = RetrievalRouter(
                TreeNavigator.from_db(LLMChooser(self.client)),
                VectorStore(CachedEmbedder(self.client, caller="vector_search")),
                limit=CONTEXT_LIMIT,
            )
        return self._router.retrieve(question, run_id=run_id, route=route)


def make_retrieve(retriever) -> Callable[[AgentState], dict]:
    def retrieve(state: AgentState) -> dict:
        # Always "both": SQL generation needs the schema and the known pitfalls.
        result = retriever.retrieve(state["clean_question"], run_id=state["run_id"], route="both")
        return {"retrieved_context": result.to_context()}

    return retrieve
