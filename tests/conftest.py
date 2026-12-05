import pytest


@pytest.fixture(autouse=True)
def _reset_gateway_state():
    from analytics_agent.gateway import cache, ratelimit

    cache.exact_cache.clear()
    ratelimit.limiter.reset()
    yield
