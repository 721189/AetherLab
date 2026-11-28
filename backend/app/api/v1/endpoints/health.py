"""Service health-check endpoint."""

import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limiter import limiter
from app.dependencies.database import get_db

router = APIRouter(tags=["Health"])
logger = logging.getLogger(__name__)


def _check_database(db: Session) -> str:
    try:
        db.execute(text("SELECT 1"))
        return "connected"
    except Exception as exc:
        logger.warning("Database health check failed (%s)", type(exc).__name__)
        return "unavailable"


def _check_redis() -> str:
    try:
        import redis

        client = redis.Redis.from_url(
            settings.REDIS_URL,
            socket_connect_timeout=1,
            socket_timeout=1,
        )
        try:
            client.ping()
            return "connected"
        finally:
            client.close()
    except Exception as exc:
        logger.warning("Redis health check failed (%s)", type(exc).__name__)
        return "unavailable"


def _check_dependencies(db: Session) -> dict[str, str]:
    return {"database": _check_database(db), "redis": _check_redis()}


@router.get(
    "/health",
    summary="Legacy service health check",
    description=(
        "Backward-compatible health response. Reports database connectivity "
        "without failing liveness; use /health/live and /health/ready for probes."
    ),
    response_description="Overall service status and database connectivity",
)
@limiter.limit("60/minute")
def health(request: Request, db: Session = Depends(get_db)):
    """Return the legacy health response with database connectivity details."""
    db_status = _check_database(db)
    return {"status": "ok", "database": db_status}


@router.get("/health/live", summary="Process liveness probe")
def health_live():
    """Report process liveness without checking external dependencies."""
    return {"status": "ok"}


@router.get("/health/ready", summary="Application readiness probe")
@limiter.limit("60/minute")
def health_ready(request: Request, db: Session = Depends(get_db)):
    dependencies = _check_dependencies(db)
    ready = all(status == "connected" for status in dependencies.values())
    return JSONResponse(
        status_code=200 if ready else 503,
        content={
            "status": "ready" if ready else "not_ready",
            "dependencies": dependencies,
        },
    )


@router.get("/health/dependencies", summary="Required dependency health")
@limiter.limit("60/minute")
def health_dependencies(request: Request, db: Session = Depends(get_db)):
    dependencies = _check_dependencies(db)
    healthy = all(status == "connected" for status in dependencies.values())
    return JSONResponse(
        status_code=200 if healthy else 503,
        content={
            "status": "ok" if healthy else "degraded",
            "dependencies": dependencies,
        },
    )
