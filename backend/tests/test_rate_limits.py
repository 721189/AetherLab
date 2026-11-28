"""Contract tests for the application's configured SlowAPI limiter."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from slowapi.util import get_remote_address

from app.core.rate_limiter import limiter
from app.main import app
from tests.conftest import register_and_verify


@pytest.fixture
def enabled_rate_limiter():
    was_enabled = limiter.enabled
    limiter.enabled = True
    yield
    limiter.enabled = was_enabled


def test_shared_limiter_uses_ip_keying_and_configured_defaults():
    assert limiter._key_func is get_remote_address
    assert limiter._default_limits
    assert limiter._headers_enabled is True


def test_supported_slowapi_starlette_versions_use_response_parameter_contract():
    from importlib.metadata import version

    from fastapi import Response

    from app.api.v1.endpoints.auth import login

    assert version("fastapi") == "0.141.1"
    assert version("slowapi") == "0.1.10"
    assert version("starlette") == "1.4.1"

    login_signature = __import__("inspect").signature(login)
    assert login_signature.parameters["response"].annotation in {Response, "Response"}


def test_login_limit_is_per_ip_and_returns_rate_limit_headers(
    client, enabled_rate_limiter
):
    _, credentials = register_and_verify(
        client,
        f"rate-limit-{uuid4().hex}@example.com",
    )
    suffix = uuid4().int % 254 + 1
    ip_a = f"198.51.100.{suffix}"
    ip_b = f"203.0.113.{suffix}"
    payload = {
        "email": credentials["email"],
        "password": credentials["password"],
    }

    with (
        TestClient(app, client=(ip_a, 12345)) as client_a,
        TestClient(app, client=(ip_b, 12345)) as client_b,
    ):
        first = client_a.post("/api/v1/auth/login", json=payload)
        assert first.status_code == 200
        assert first.headers["X-RateLimit-Limit"] == "5"
        assert first.headers["X-RateLimit-Remaining"] == "4"
        assert "X-RateLimit-Reset" in first.headers
        assert "Retry-After" in first.headers

        for _ in range(4):
            assert client_a.post(
                "/api/v1/auth/login", json=payload
            ).status_code == 200

        limited = client_a.post("/api/v1/auth/login", json=payload)
        assert limited.status_code == 429
        assert limited.headers["X-RateLimit-Limit"] == "5"
        assert limited.headers["X-RateLimit-Remaining"] == "0"
        assert limited.headers["Retry-After"].isdigit()
        assert limited.json()["retry_after"] == limited.headers["Retry-After"]

        assert client_b.post("/api/v1/auth/login", json=payload).status_code == 200
