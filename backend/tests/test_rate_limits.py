"""Tests for the rate-limiter implementation currently shipped by AetherLab.

Provider/user quota abstractions are not implemented in app.core.rate_limiter;
their future contract is tracked separately rather than tested through
nonexistent imports.
"""

from app.core.rate_limiter import limiter, rate_limit_exceeded_handler


def test_shared_slowapi_limiter_is_configured():
    assert limiter is not None
    assert limiter._default_limit


def test_limiter_uses_configured_storage_backend():
    # The configured URI is either Redis (shared deployment state) or the
    # explicitly permitted local/testing memory fallback.
    assert limiter._storage_uri.startswith(("redis://", "rediss://", "memory://"))


def test_rate_limit_exception_handler_is_available():
    # FastAPI registers this handler for SlowAPI's RateLimitExceeded.
    assert callable(rate_limit_exceeded_handler)
