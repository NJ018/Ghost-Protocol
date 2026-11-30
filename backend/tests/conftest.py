import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def clear_cache():
    # DRF throttles count requests in the cache, which outlives a single test.
    cache.clear()
    yield
    cache.clear()
