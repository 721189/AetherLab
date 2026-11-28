"""Shared rate-limiting configuration powered by slowapi.

Storage backend resolution
--------------------------
The limiter state MUST be shared across all API replicas — with per-process
``memory://`` storage, three Render instances each allow the full quota.
Since Redis is already a hard dependency (Celery broker/backend), it is used
as the rate-limit store when reachable, with a graceful fallback to in-memory
storage for local development and tests without a running Redis.

All endpoint modules import the single shared ``limiter`` instance so
decorators stay consistent.
"""

from __future__ import annotations

import logging

from fastapi import Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.core.config import settings

logger = logging.getLogger(__name__)


def _resolve_storage_uri() -> str:
    """Prefer Redis-backed rate limiting; behaviour depends on APP_ENV.

    development/testing : Redis unreachable -> memory fallback (convenient).
    staging/production  : Redis unreachable -> FAIL STARTUP. With per-process
                          memory storage, N replicas each grant the full quota
                          — silently multiplying every limit by N. That is an
                          unsafe deployment, so we refuse to boot instead.
                          Staging mirrors production here deliberately: a
                          staging rehearsal must prove the real limiter works.
    """
    redis_url = settings.REDIS_URL
    client = None
    try:
        import redis

        client = redis.Redis.from_url(
            redis_url,
            socket_connect_timeout=1,
            socket_timeout=1,
        )
        client.ping()
        logger.info("Rate limiter using distributed Redis storage")
        return redis_url
    except Exception as exc:
        if settings.APP_ENV in ("staging", "production"):
            # Fail closed: an unenforceable rate limiter in a multi-instance
            # deployment is a security/cost incident waiting to happen.
            # Staging is included so rehearsals prove the real limiter.
            raise RuntimeError(
                "REDIS_URL is unreachable and APP_ENV is staging or production: "
                "refusing to start with per-process rate-limit storage. Fix "
                "Redis connectivity."
            ) from None
        logger.warning(
            "Redis unreachable (%s); rate limiter falling back to per-process "
            "memory storage. NOT suitable for multi-instance deployments.",
            exc.__class__.__name__,
        )
        return "memory://"
    finally:
        if client is not None:
            client.close()


limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["1000/hour"],
    storage_uri=_resolve_storage_uri(),
    headers_enabled=True,
)


def _patch_slowapi_starlette_compat() -> None:
    """Skip SlowAPI header injection until FastAPI wraps non-Response returns."""
    from slowapi.extension import Limiter as _Limiter
    from starlette.responses import Response as _StarletteResponse

    _original_inject = _Limiter._inject_headers  # type: ignore[attr-defined]

    def _safe_inject(self, response, rate_limit, *args, **kwargs):
        if not isinstance(response, _StarletteResponse):
            return response
        return _original_inject(self, response, rate_limit, *args, **kwargs)

    _Limiter._inject_headers = _safe_inject  # type: ignore[attr-defined]


_patch_slowapi_starlette_compat()


def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """Return a structured 429 response when a limit is exceeded."""
    rate_limit_response = JSONResponse(
        content={},
        headers=dict(exc.headers) if exc.headers else {},
    )
    limiter._inject_headers(
        rate_limit_response,
        request.state.view_rate_limit,
    )
    headers = {
        key: value
        for key, value in rate_limit_response.headers.items()
        if key.lower() not in {"content-length", "content-type"}
    }
    return JSONResponse(
        status_code=429,
        headers=headers,
        content={
            "detail": "Rate limit exceeded",
            "code": "rate_limit_exceeded",
            "retry_after": headers.get("retry-after"),
        },
    )
