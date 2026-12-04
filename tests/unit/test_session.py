import time

import pytest

from analytics_agent.api.deps import database_check
from analytics_agent.db import session as db_session

pytestmark = pytest.mark.week1


def test_connect_timeout_is_short_and_applied():
    args = db_session._connect_args()
    assert 1 <= args["connect_timeout"] <= 10


@pytest.fixture
def unreachable_db(monkeypatch):
    # Nothing listens on port 1, so the connection can never succeed.
    monkeypatch.setenv("AGENT_RW_URL", "postgresql+psycopg://x:x@127.0.0.1:1/analytics")
    db_session.get_rw_engine.cache_clear()
    yield
    db_session.get_rw_engine.cache_clear()


def test_health_check_fails_fast_when_database_is_unreachable(unreachable_db):
    start = time.monotonic()
    assert database_check() is False
    assert time.monotonic() - start < 10
