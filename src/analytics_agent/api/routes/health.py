"""Health endpoint (Week 1, Day 6)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from analytics_agent import __version__
from analytics_agent.api.deps import database_check
from analytics_agent.schemas.api import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health(response: Response, db_ok: Annotated[bool, Depends(database_check)]) -> HealthResponse:
    if not db_ok:
        response.status_code = 503
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        version=__version__,
        database="up" if db_ok else "down",
    )
