"""Tests for the shared SlowAPI rate limiter and its error response."""

import json
from types import SimpleNamespace

from starlette.requests import Request

from app.core.rate_limiter import limiter, rate_limit_exceeded_handler


def test_shared_limiter_is_configured():
    assert limiter is not None
    assert limiter._default_limits


def test_rate_limit_handler_returns_structured_429():
    request = Request(
        {"type": "http", "method": "GET", "path": "/test", "headers": []}
    )
    error = SimpleNamespace(
        retry_after=15,
        headers={"Retry-After": "15"},
    )

    response = rate_limit_exceeded_handler(request, error)

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "15"
    assert json.loads(response.body) == {
        "detail": "Rate limit exceeded",
        "code": "rate_limit_exceeded",
        "retry_after": "15",
    }
