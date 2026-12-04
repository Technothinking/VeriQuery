import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

from analytics_agent.api.deps import database_check
from analytics_agent.api.main import create_app

pytestmark = [pytest.mark.week1, pytest.mark.integration]
load_dotenv()


def test_database_check_reaches_real_database():
    assert database_check() is True


def test_health_endpoint_against_real_database():
    r = TestClient(create_app()).get("/health")
    assert r.status_code == 200
    assert r.json()["database"] == "up"
