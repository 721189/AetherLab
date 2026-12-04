from datetime import datetime
from typing import List

from sqlalchemy import exists, or_
from sqlalchemy.orm import Session

from app.models.environmental_reading import EnvironmentalReading
from app.models.monitored_location import MonitoredLocation


class EnvironmentalRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(self, data: dict) -> EnvironmentalReading:
        # Only persist keys that map to model columns so unknown provider
        # extras (e.g. "error") never blow up on INSERT.
        columns = {
            c.name for c in EnvironmentalReading.__table__.columns
        }
        payload = {k: v for k, v in data.items() if k in columns}
        reading = EnvironmentalReading(**payload)
        self.db.add(reading)
        self.db.commit()
        self.db.refresh(reading)
        return reading

    def get_latest_by_location(
        self,
        location_name: str,
        owner_id: int,
        limit: int = 10,
    ) -> List[EnvironmentalReading]:
        return (
            self._visible_readings(owner_id)
            .filter(EnvironmentalReading.location_name == location_name)
            .order_by(
                EnvironmentalReading.recorded_at.desc(),
                EnvironmentalReading.id.desc(),
            )
            .limit(limit)
            .all()
        )

    def get_by_location_since(
        self,
        location_name: str,
        since: datetime,
        owner_id: int,
    ) -> List[EnvironmentalReading]:
        return (
            self._visible_readings(owner_id)
            .filter(
                EnvironmentalReading.location_name == location_name,
                EnvironmentalReading.recorded_at >= since,
            )
            .order_by(
                EnvironmentalReading.recorded_at.desc(),
                EnvironmentalReading.id.desc(),
            )
            .all()
        )

    def get_by_geofence(
        self,
        lat: float,
        lon: float,
        radius_km: float,
        owner_id: int,
        limit: int = 100,
    ) -> List[EnvironmentalReading]:
        """Readings within a simplified lat/lon bounding box.

        A production deployment should replace this with PostGIS/geoalchemy2;
        this approximation is fine for coarse "nearby" queries.
        """
        degrees = radius_km / 111.0
        return (
            self._visible_readings(owner_id)
            .filter(
                EnvironmentalReading.lat.between(lat - degrees, lat + degrees),
                EnvironmentalReading.lon.between(lon - degrees, lon + degrees),
            )
            .limit(limit)
            .all()
        )

    def get_by_id_for_owner(
        self,
        reading_id: int,
        owner_id: int,
    ) -> EnvironmentalReading | None:
        return (
            self._visible_readings(owner_id)
            .filter(EnvironmentalReading.id == reading_id)
            .first()
        )

    def _visible_readings(self, owner_id: int):
        matching_coordinates = (
            MonitoredLocation.name == EnvironmentalReading.location_name,
            MonitoredLocation.latitude == EnvironmentalReading.lat,
            MonitoredLocation.longitude == EnvironmentalReading.lon,
        )
        matching_location = exists().where(
            *matching_coordinates,
            or_(
                MonitoredLocation.user_id.is_(None),
                MonitoredLocation.user_id == owner_id,
            ),
        ).correlate(EnvironmentalReading)
        another_owner_location = exists().where(
            *matching_coordinates,
            MonitoredLocation.user_id.is_not(None),
            MonitoredLocation.user_id != owner_id,
        ).correlate(EnvironmentalReading)
        # Legacy snapshots have no location foreign key, so only expose rows
        # that exactly match an unambiguous global or caller-owned location.
        return self.db.query(EnvironmentalReading).filter(
            matching_location,
            ~another_owner_location,
        )
