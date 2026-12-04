from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.dependencies.auth import get_current_user
from app.dependencies.database import get_db
from app.models.user import User
from app.schemas.environmental import (
    EnvironmentalReadingResponse,
    EnvironmentalSummary,
)
from app.services.environmental_service import EnvironmentalService

router = APIRouter(prefix="/environmental", tags=["Environmental"])


@router.get(
    "/latest",
    response_model=list[EnvironmentalSummary],
    summary="Get the latest environmental readings",
    description=(
        "Return the most recent readings for a global or caller-owned "
        "monitored location."
    ),
    response_description="A list of the latest environmental summaries",
)
def get_latest_environmental(
    location_name: str = Query(..., min_length=1, max_length=255),
    limit: int = Query(10, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the most recent readings recorded for a location."""
    service = EnvironmentalService(db)
    readings = service.get_latest_readings(
        location_name, current_user.id, limit
    )
    return [EnvironmentalSummary.model_validate(r) for r in readings]


@router.get(
    "/historical",
    response_model=list[EnvironmentalSummary],
    summary="Get historical environmental readings",
    description=(
        "Return readings for a global or caller-owned monitored location "
        "within the last ``hours``."
    ),
    response_description="A list of historical environmental summaries",
)
def get_historical_environmental(
    location_name: str = Query(..., min_length=1, max_length=255),
    hours: int = Query(24, ge=1, le=168),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return readings recorded for a location within the last ``hours``."""
    service = EnvironmentalService(db)
    readings = service.get_historical_readings(
        location_name, current_user.id, hours
    )
    return [EnvironmentalSummary.model_validate(r) for r in readings]


@router.get(
    "/readings/{reading_id}",
    response_model=EnvironmentalReadingResponse,
    summary="Get a single environmental reading",
    description=(
        "Return a reading by ID when its monitored location is global or "
        "owned by the authenticated caller."
    ),
    response_description="The detailed environmental reading",
)
def get_reading(
    reading_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return a single fully-detailed environmental reading by ID."""
    reading = EnvironmentalService(db).repo.get_by_id_for_owner(
        reading_id, current_user.id
    )
    if not reading:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Reading not found",
        )
    return reading


@router.get(
    "/",
    response_model=list[EnvironmentalSummary],
    summary="Get readings by geographic filter",
    description=(
        "Return readings near a geographic point within a radius (a simplified "
        "geofence), limited to global or caller-owned monitored locations."
    ),
    response_description="A list of environmental summaries near the point",
)
def get_readings_by_filter(
    lat: float = Query(...),
    lon: float = Query(...),
    radius_km: float = Query(50, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return readings near a geographic point (simplified geofence)."""
    service = EnvironmentalService(db)
    readings = service.repo.get_by_geofence(
        lat, lon, radius_km, current_user.id
    )
    return [EnvironmentalSummary.model_validate(r) for r in readings]
