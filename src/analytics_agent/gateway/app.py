"""LLM gateway service (Week 2).

Run:  uvicorn analytics_agent.gateway.app:app --port 8001
Docs: http://localhost:8001/docs
"""

from __future__ import annotations

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse

from analytics_agent import __version__
from analytics_agent.core.errors import AgentError
from analytics_agent.core.logging import configure_logging, get_logger
from analytics_agent.gateway import cache, embeddings, router, usage
from analytics_agent.schemas.gateway import (
    ChatRequest,
    ChatResponse,
    EmbedRequest,
    EmbedResponse,
    UsageResponse,
)

log = get_logger(__name__)


def create_gateway_app() -> FastAPI:
    configure_logging()
    app = FastAPI(
        title="VeriQuery LLM Gateway",
        version=__version__,
        description="Single entry point for every model call: routing, fallback, budgets, "
        "rate limits, caching, usage logging.",
    )

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "service": "gateway", "version": __version__}

    @app.post("/gateway/v1/chat", response_model=ChatResponse)
    def chat(req: ChatRequest) -> ChatResponse:
        # Plain `def`: FastAPI runs it in a worker thread (LiteLLM and SQLAlchemy are sync).
        return router.chat(req)

    @app.post("/gateway/v1/embeddings", response_model=EmbedResponse)
    def embed(req: EmbedRequest) -> EmbedResponse:
        return embeddings.embed(req)

    @app.get("/gateway/v1/usage", response_model=UsageResponse)
    def usage_report(
        run_id: str | None = None, limit: int = Query(50, ge=1, le=500)
    ) -> UsageResponse:
        return usage.get_usage(run_id=run_id, limit=limit)

    @app.get("/gateway/v1/cache")
    def cache_stats() -> dict:
        return cache.exact_cache.stats()

    @app.post("/gateway/v1/cache/clear")
    def cache_clear() -> dict:
        cache.exact_cache.clear()
        return {"cleared": True}

    @app.exception_handler(AgentError)
    async def handle_agent_error(request: Request, exc: AgentError) -> JSONResponse:
        log.warning("agent_error", code=exc.code, path=request.url.path, message=exc.message)
        return JSONResponse(status_code=exc.http_status, content={"error": exc.to_dict()})

    return app


app = create_gateway_app()
