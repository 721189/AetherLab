"""Service liveness and dependency-readiness endpoints."""

import logging

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.rate_limiter import limiter
from app.dependencies.database import get_db

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Health"])


@router.get(
    "/health/live",
    summary="Process liveness",
    description="Reports whether the API process can serve requests. Does not check dependencies.",
)
@limiter.limit("60/minute")
def health_live(request: Request):
    return {"status": "alive"}


@router.get(
    "/health/ready",
    summary="Dependency readiness",
    description="Returns HTTP 503 when PostgreSQL is unavailable.",
    response_description="Readiness status and database connectivity",
)
@router.get(
    "/health",
    summary="Legacy readiness alias",
    description="Backward-compatible alias for the dependency readiness check.",
    include_in_schema=False,
)
@limiter.limit("60/minute")
def health_ready(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        logger.warning("Readiness check failed: database unavailable", exc_info=True)
        response.status_code = 503
        return {"status": "not_ready", "database": "unavailable"}

    return {"status": "ready", "database": "connected"}
