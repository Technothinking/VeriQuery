"""FastAPI application (Week 1, Day 6).

Run locally:  uvicorn analytics_agent.api.main:app --port 8000
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from analytics_agent import __version__
from analytics_agent.api.routes import health
from analytics_agent.core.errors import AgentError
from analytics_agent.core.logging import configure_logging, get_logger

log = get_logger(__name__)


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(
        title="VeriQuery",
        version=__version__,
        description="Trustworthy analytics agent API.",
    )
    app.include_router(health.router)
    # Week 3+: ask, runs and approvals routers are added here.

    @app.exception_handler(AgentError)
    async def handle_agent_error(request: Request, exc: AgentError) -> JSONResponse:
        log.warning("agent_error", code=exc.code, path=request.url.path, message=exc.message)
        return JSONResponse(status_code=exc.http_status, content={"error": exc.to_dict()})

    return app


app = create_app()
