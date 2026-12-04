import pytest
from fastapi.testclient import TestClient

from analytics_agent import __version__
from analytics_agent.api.deps import database_check
from analytics_agent.api.main import create_app
from analytics_agent.core.errors import PermissionDenied

pytestmark = pytest.mark.week1


def _client(db_ok: bool) -> TestClient:
    app = create_app()
    app.dependency_overrides[database_check] = lambda: db_ok
    return TestClient(app)


def test_health_ok_when_database_is_up():
    r = _client(True).get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "version": __version__, "database": "up"}


def test_health_degraded_returns_503_when_database_is_down():
    r = _client(False).get("/health")
    assert r.status_code == 503
    assert r.json()["status"] == "degraded"
    assert r.json()["database"] == "down"


def test_agent_errors_become_json_responses():
    app = create_app()

    @app.get("/boom")
    def boom():
        raise PermissionDenied("no access", details={"table": "customers"})

    r = TestClient(app).get("/boom")
    assert r.status_code == 403
    assert r.json() == {
        "error": {
            "code": "permission_denied",
            "message": "no access",
            "details": {"table": "customers"},
        }
    }


def test_openapi_lists_health_route():
    r = _client(True).get("/openapi.json")
    assert r.status_code == 200
    assert "/health" in r.json()["paths"]
