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

Compatibility constraint
------------------------
This application pins FastAPI 0.141.1, SlowAPI 0.1.10, and Starlette 1.4.1.
For synchronous decorators under this combination, each decorated FastAPI
endpoint must accept an explicit ``response: fastapi.Response`` parameter.
SlowAPI receives that Starlette Response and injects the public rate-limit
headers itself. 429 responses use ``RateLimitExceeded.headers`` in the
application exception handler; this module does not monkeypatch SlowAPI.
"""

from __future__ import annotations

import logging
import time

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
    try:
        import redis

        client = redis.Redis.from_url(redis_url, socket_connect_timeout=1)
        client.ping()
        logger.info("Rate limiter using distributed Redis storage: %s", redis_url)
        return redis_url
    except Exception as exc:
        if settings.APP_ENV in ("staging", "production"):
            # Fail closed: an unenforceable rate limiter in a multi-instance
            # deployment is a security/cost incident waiting to happen.
            # Staging is included so rehearsals prove the real limiter.
            raise RuntimeError(
                "REDIS_URL is unreachable and APP_ENV=production: refusing to "
                "start with per-process rate-limit storage (limits would be "
                f"multiplied by the replica count). Fix Redis connectivity. "
                f"Underlying error: {exc.__class__.__name__}: {exc}"
            ) from exc
        logger.warning(
            "Redis unreachable (%s); rate limiter falling back to per-process "
            "memory storage. NOT suitable for multi-instance deployments.",
            exc.__class__.__name__,
        )
        return "memory://"


limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["1000/hour"],
    storage_uri=_resolve_storage_uri(),
    headers_enabled=True,
)


def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """Return a structured 429 response using SlowAPI limit state."""
    headers = dict(exc.headers) if exc.headers else {}
    current_limit = getattr(request.state, "view_rate_limit", None)
    if current_limit is not None:
        try:
            rate_limit_item, rate_limit_args = current_limit
            reset_epoch, remaining = limiter.limiter.get_window_stats(
                rate_limit_item,
                *rate_limit_args,
            )
            headers["X-RateLimit-Limit"] = str(rate_limit_item.amount)
            headers["X-RateLimit-Remaining"] = str(remaining)
            headers["X-RateLimit-Reset"] = str(reset_epoch)
            headers["Retry-After"] = str(max(0, int(reset_epoch - time.time())))
        except Exception:
            logger.exception("Could not construct detailed rate-limit headers")
    return JSONResponse(
        status_code=429,
        headers=headers,
        content={
            "detail": "Rate limit exceeded",
            "code": "rate_limit_exceeded",
            "retry_after": (
                headers.get("retry-after") or headers.get("Retry-After")
            ),
        },
    )
