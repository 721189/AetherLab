"""Contract tests for the shared SlowAPI request limiter."""

from uuid import uuid4

import pytest
import redis
from fastapi.testclient import TestClient
from limits import RateLimitItemPerMinute
from limits.storage import RedisStorage
from limits.strategies import FixedWindowRateLimiter

from app.core.config import settings
from app.core import rate_limiter as rate_limiter_module
from app.core.rate_limiter import limiter
from app.main import app
from tests.conftest import register_and_verify


@pytest.fixture
def enabled_rate_limiter():
    was_enabled = limiter.enabled
    limiter.enabled = True
    yield
    limiter.enabled = was_enabled


def _client(remote_ip: str) -> TestClient:
    return TestClient(app, client=(remote_ip, 12345))


def test_login_rate_limit_is_per_ip_and_returns_headers(
    client, enabled_rate_limiter
):
    _, credentials = register_and_verify(
        client,
        f"rate-limit-{uuid4().hex}@example.com",
    )
    suffix = uuid4().int % 254 + 1
    ip_a = f"198.51.100.{suffix}"
    ip_b = f"203.0.113.{suffix}"
    login_payload = {
        "email": credentials["email"],
        "password": credentials["password"],
    }

    with _client(ip_a) as client_a, _client(ip_b) as client_b:
        first = client_a.post("/api/v1/auth/login", json=login_payload)
        assert first.status_code == 200
        assert first.headers["X-RateLimit-Limit"] == "5"
        assert first.headers["X-RateLimit-Remaining"] == "4"
        assert "X-RateLimit-Reset" in first.headers
        assert "Retry-After" in first.headers

        for _ in range(4):
            assert client_a.post(
                "/api/v1/auth/login", json=login_payload
            ).status_code == 200

        blocked = client_a.post("/api/v1/auth/login", json=login_payload)
        assert blocked.status_code == 429
        assert blocked.headers["X-RateLimit-Limit"] == "5"
        assert blocked.headers["X-RateLimit-Remaining"] == "0"
        assert "X-RateLimit-Reset" in blocked.headers
        assert blocked.headers["Retry-After"].isdigit()
        assert blocked.json() == {
            "detail": "Rate limit exceeded",
            "code": "rate_limit_exceeded",
            "retry_after": blocked.headers["Retry-After"],
        }

        other_ip = client_b.post("/api/v1/auth/login", json=login_payload)
        assert other_ip.status_code == 200


def _patch_redis_probe(monkeypatch, probe):
    options = {}

    def from_url(url, **kwargs):
        options["url"] = url
        options.update(kwargs)
        return probe

    monkeypatch.setattr(
        redis.Redis,
        "from_url",
        staticmethod(from_url),
    )
    return options


class _RedisProbe:
    def __init__(self, error=None):
        self.error = error
        self.closed = False

    def ping(self):
        if self.error:
            raise self.error

    def close(self):
        self.closed = True


def test_storage_probe_uses_bounded_timeouts_and_closes_client(monkeypatch):
    redis_url = "redis://localhost:6379/2"
    probe = _RedisProbe()
    options = _patch_redis_probe(monkeypatch, probe)
    monkeypatch.setattr(rate_limiter_module.settings, "APP_ENV", "testing")
    monkeypatch.setattr(rate_limiter_module.settings, "REDIS_URL", redis_url)

    assert rate_limiter_module._resolve_storage_uri() == redis_url
    assert options == {
        "url": redis_url,
        "socket_connect_timeout": 1,
        "socket_timeout": 1,
    }
    assert probe.closed


def test_development_uses_memory_when_redis_probe_fails(monkeypatch):
    probe = _RedisProbe(ConnectionError("probe-failure-details"))
    _patch_redis_probe(monkeypatch, probe)
    monkeypatch.setattr(rate_limiter_module.settings, "APP_ENV", "development")
    monkeypatch.setattr(
        rate_limiter_module.settings,
        "REDIS_URL",
        "redis://localhost:6379/2",
    )

    assert rate_limiter_module._resolve_storage_uri() == "memory://"
    assert probe.closed


@pytest.mark.parametrize("app_env", ["staging", "production"])
def test_hardened_environments_fail_closed_without_leaking_probe_error(
    monkeypatch, app_env
):
    probe = _RedisProbe(ConnectionError("probe-failure-details"))
    _patch_redis_probe(monkeypatch, probe)
    monkeypatch.setattr(rate_limiter_module.settings, "APP_ENV", app_env)
    monkeypatch.setattr(
        rate_limiter_module.settings,
        "REDIS_URL",
        "redis://localhost:6379/2",
    )

    with pytest.raises(RuntimeError, match="refusing to start") as exc_info:
        rate_limiter_module._resolve_storage_uri()

    assert "probe-failure-details" not in str(exc_info.value)
    assert probe.closed


@pytest.mark.integration
def test_redis_rate_limit_state_is_shared_across_storage_instances():
    probe = redis.Redis.from_url(
        settings.REDIS_URL,
        socket_connect_timeout=1,
        socket_timeout=1,
    )
    try:
        probe.ping()
    except redis.RedisError as exc:
        probe.close()
        pytest.skip(
            "Redis integration requirement: configured Redis is unreachable "
            f"({type(exc).__name__})"
        )
    probe.close()

    storage_a = RedisStorage(
        settings.REDIS_URL,
        socket_connect_timeout=1,
        socket_timeout=1,
    )
    storage_b = RedisStorage(
        settings.REDIS_URL,
        socket_connect_timeout=1,
        socket_timeout=1,
    )
    strategy_a = FixedWindowRateLimiter(storage_a)
    strategy_b = FixedWindowRateLimiter(storage_b)
    key = f"aetherlab-rate-limit-test:{uuid4().hex}"
    limit = RateLimitItemPerMinute(1)

    try:
        assert strategy_a.hit(limit, key)
        assert not strategy_b.hit(limit, key)
    finally:
        storage_a.clear(key)
        storage_a.storage.close()
        storage_b.storage.close()


def test_limiter_uses_ip_keys_and_enables_response_headers():
    assert limiter._key_func.__name__ == "get_remote_address"
    assert limiter._headers_enabled is True
    assert limiter._default_limits
