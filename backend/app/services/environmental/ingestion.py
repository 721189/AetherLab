"""Environmental ingestion orchestration — the single canonical path.

    ProviderRegistry (openweather | openaq | nasa | copernicus)
        |
    EnvironmentalIngestionService
        .ingest_weather()      -> canonical observations -> DB
        .ingest_air_quality()  -> canonical observations -> DB (+ AQI record)
        .ingest_satellite(src) -> canonical observations -> DB

Every provider's output is normalised into EnvironmentalObservation records
and persisted into ``environmental_observations`` — no provider-specific JSON
ever reaches the database. Celery tasks call this service; the legacy
flattened EnvironmentalReading snapshot is derived only for API compatibility.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List

from sqlalchemy.orm import Session

from app.models.environmental_observation import EnvironmentalObservationRecord
from app.schemas.environmental import EnvironmentalObservation
from app.services.providers.base import ProviderError


class EnvironmentalObservationRepository:
    """Persistence for canonical observations.

    Persistence is **batch-atomic** and **idempotent**:

    - ``create_many`` inserts the whole batch in a single transaction and
      rolls back completely if anything fails — no partial batch is ever
      committed.
    - Every observation is tagged with ``observation_hash`` (SHA-256 of the
      canonical dedup key: source + dataset + product + scene_id + variable +
      location + observed_at). Pre-existing rows with the same hash are
      skipped, so a Celery retry or re-fetching the same satellite scene can
      never produce a duplicate observation.
    """

    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def compute_observation_hash(obs: EnvironmentalObservation) -> str:
        """SHA-256 over the canonical dedup key for one observation.

        The key intentionally excludes the numeric value and retrieval time:
        the same measurement (same source scene, variable, place and time)
        must hash identically across retries even if the provider payload
        differs slightly.
        """
        scene_id = None
        if isinstance(obs.provenance, dict):
            scene_id = obs.provenance.get("scene_id")

        canonical = json.dumps(
            {
                "source": obs.source,
                "dataset": obs.dataset,
                "product": obs.product,
                "scene_id": scene_id,
                "variable": obs.variable,
                "location_id": obs.location_id,
                "location": (round(obs.latitude, 5), round(obs.longitude, 5)),
                "observed_at": (
                    EnvironmentalObservationRepository._utc(obs.observed_at).isoformat()
                    if obs.observed_at else None
                ),
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def _utc(dt: Any) -> Any:
        """Normalise a timestamp to timezone-aware UTC.

        Naive datetimes are assumed to be UTC and are tagged as such;
        aware datetimes are converted to UTC. This guarantees everything
        stored in ``environmental_observations`` is canonical UTC regardless
        of what a provider returns.
        """
        if dt is None:
            return None
        from datetime import timezone

        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)

    def _to_record(
        self, obs: EnvironmentalObservation
    ) -> EnvironmentalObservationRecord:
        return EnvironmentalObservationRecord(
            source=obs.source,
            dataset=obs.dataset,
            product=obs.product,
            processing_level=obs.processing_level,
            variable=obs.variable,
            value=obs.value,
            unit=obs.unit,
            latitude=obs.latitude,
            longitude=obs.longitude,
            location_name=obs.location_name,
            location_id=obs.location_id,
            observed_at=self._utc(obs.observed_at),
            acquisition_time=self._utc(obs.acquisition_time),
            retrieved_at=self._utc(obs.retrieved_at),
            averaging_period=obs.averaging_period,
            resolution=obs.resolution,
            quality=obs.quality,
            # JSONB columns accept native dicts on PostgreSQL (and serialise
            # them as JSON on SQLite) — do NOT json.dumps here.
            quality_flags=obs.quality_flags if obs.quality_flags else None,
            provenance=obs.provenance if obs.provenance else None,
            uncertainty=obs.uncertainty,
            confidence=obs.confidence,
            quality_score=obs.quality_score,
            data_completeness=obs.data_completeness,
            observation_hash=self.compute_observation_hash(obs),
        )

    def create_from(
        self, obs: EnvironmentalObservation
    ) -> EnvironmentalObservationRecord | None:
        records = self.create_many([obs])
        return records[0] if records else None

    def create_many(
        self, observations: List[EnvironmentalObservation]
    ) -> List[EnvironmentalObservationRecord]:
        """Insert a batch atomically; idempotently skip existing observations.

        Dedup is **database-native** (``ON CONFLICT DO NOTHING``), not
        application-level check-then-insert. This makes ingestion safe under
        concurrent Celery workers: two tasks that fetch the same scene cannot
        both insert it — the UNIQUE index on ``observation_hash`` guarantees
        idempotency at the database level, eliminating the race condition that
        a read-then-write pattern would have.

        If anything fails, the entire batch is rolled back (no partial writes).
        """
        if not observations:
            return []

        table = EnvironmentalObservationRecord.__table__
        row_dicts = []
        for obs in observations:
            rec = self._to_record(obs)
            row_dicts.append(
                {
                    "source": rec.source,
                    "dataset": rec.dataset,
                    "product": rec.product,
                    "processing_level": rec.processing_level,
                    "resolution": rec.resolution,
                    "variable": rec.variable,
                    "value": rec.value,
                    "unit": rec.unit,
                    "latitude": rec.latitude,
                    "longitude": rec.longitude,
                    "location_name": rec.location_name,
                    "location_id": rec.location_id,
                    "observed_at": rec.observed_at,
                    "acquisition_time": rec.acquisition_time,
                    "retrieved_at": rec.retrieved_at,
                    "averaging_period": rec.averaging_period,
                    "quality": rec.quality,
                    "quality_score": rec.quality_score,
                    "data_completeness": rec.data_completeness,
                    "confidence": rec.confidence,
                    "uncertainty": rec.uncertainty,
                    "provenance": rec.provenance,
                    "quality_flags": rec.quality_flags,
                    "observation_hash": rec.observation_hash,
                }
            )

        try:
            # Database-native dedup: ON CONFLICT DO NOTHING makes the insert
            # idempotent even under concurrent workers. The UNIQUE index on
            # observation_hash guarantees no duplicate rows.
            dialect_name = self.db.get_bind().dialect.name
            if dialect_name == "postgresql":
                from sqlalchemy.dialects.postgresql import insert as dialect_insert
            elif dialect_name == "sqlite":
                from sqlalchemy.dialects.sqlite import insert as dialect_insert
            else:
                raise NotImplementedError(
                    "Environmental observation ingestion supports PostgreSQL "
                    f"and SQLite, not {dialect_name!r}"
                )

            stmt = (
                dialect_insert(table)
                .values(row_dicts)
                .on_conflict_do_nothing(
                    index_elements=[table.c.observation_hash]
                )
                .returning(table.c.id)
            )
            inserted_ids = self.db.execute(stmt).scalars().all()
            self.db.commit()
            if not inserted_ids:
                return []
            inserted = (
                self.db.query(EnvironmentalObservationRecord)
                .filter(EnvironmentalObservationRecord.id.in_(inserted_ids))
                .all()
            )
            return inserted
        except Exception:
            self.db.rollback()  # atomic: no partial batch
            raise


class ProviderRegistry:
    """Single lookup of every environmental data provider by name."""

    _instances: dict = {}

    @classmethod
    def get(cls, name: str):
        name = name.lower()
        if name in cls._instances:
            return cls._instances[name]

        import os

        from app.core.config import settings

        if name == "openweather":
            from app.services.providers.openweather_provider import OpenWeatherProvider

            instance = OpenWeatherProvider(
                settings.OPENWEATHER_API_KEY or os.getenv("OPENWEATHER_API_KEY", "")
            )
        elif name == "openaq":
            from app.services.providers.openaq_provider import OpenAQProvider

            instance = OpenAQProvider(
                settings.OPENAQ_API_KEY or os.getenv("OPENAQ_API_KEY", "")
            )
        elif name == "nasa":
            from app.services.providers.satellite import NASAProvider

            instance = NASAProvider()
        elif name == "copernicus":
            from app.services.providers.copernicus_provider import CopernicusProvider

            instance = CopernicusProvider(
                username=settings.COPERNICUS_USERNAME,
                password=settings.COPERNICUS_PASSWORD,
            )
        elif name == "sentinel2":
            from app.services.providers.sentinel2_provider import Sentinel2Provider

            instance = Sentinel2Provider()
        else:
            raise KeyError(f"Unknown environmental provider {name!r}")

        cls._instances[name] = instance
        return instance

    @classmethod
    def names(cls) -> List[str]:
        return ["openweather", "openaq", "nasa", "copernicus"]

    @classmethod
    def satellite_names(cls) -> List[str]:
        return ["nasa", "copernicus", "sentinel2"]

    @classmethod
    def get_satellite(cls, name: str):
        """Look up a satellite provider, rejecting non-satellite sources.

        Point-observation providers (OpenWeather, OpenAQ) implement the
        ``EnvironmentalProvider`` interface and must never be addressable
        through the satellite catalogue API. This guard enforces that.
        """
        name = name.lower()
        if name not in cls.satellite_names():
            raise KeyError(
                f"Unknown satellite provider {name!r}; "
                f"available satellite sources: {cls.satellite_names()}"
            )
        return cls.get(name)


class EnvironmentalIngestionService:
    """Orchestrates every provider into one canonical persistence path."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = EnvironmentalObservationRepository(db)

    # ------------------------------------------------------------------
    # Point-observation sources
    # ------------------------------------------------------------------
    async def ingest_weather(
        self,
        lat: float,
        lon: float,
        location_name: str,
        location_id: int | None = None,
    ) -> List[EnvironmentalObservation]:
        provider = ProviderRegistry.get("openweather")
        observations = await provider.fetch_latest(lat, lon, location_name)
        observations = self._validate_provider_result(observations, "openweather")
        return self.repo.create_many(
            self._attach_location_id(observations, location_id)
        )

    async def ingest_air_quality(
        self,
        lat: float,
        lon: float,
        location_name: str,
        location_id: int | None = None,
    ) -> List[EnvironmentalObservation]:
        provider = ProviderRegistry.get("openaq")
        observations = await provider.fetch_latest(lat, lon, location_name)
        observations = self._validate_provider_result(observations, "openaq")
        return self.repo.create_many(
            self._attach_location_id(observations, location_id)
        )

    @staticmethod
    def _validate_provider_result(
        result: Any, provider_name: str
    ) -> List[EnvironmentalObservation]:
        if not isinstance(result, list) or not all(
            isinstance(observation, EnvironmentalObservation)
            for observation in result
        ):
            raise ProviderError(
                f"{provider_name} returned an invalid observation result"
            )
        return result

    @staticmethod
    def _attach_location_id(
        observations: List[EnvironmentalObservation],
        location_id: int | None,
    ) -> List[EnvironmentalObservation]:
        if location_id is None:
            return observations
        return [
            observation.model_copy(update={"location_id": location_id})
            for observation in observations
        ]

    # ------------------------------------------------------------------
    # Satellite sources (catalogue-driven protocol)
    # ------------------------------------------------------------------
    async def ingest_satellite(
        self,
        lat: float,
        lon: float,
        location_name: str = "",
        source: str = "nasa",
        location_id: int | None = None,
    ) -> List[EnvironmentalObservation]:
        provider = ProviderRegistry.get(source)
        scenes = await provider.search(lat, lon)
        if not scenes:
            raise RuntimeError(f"No scenes found for {source} at ({lat}, {lon})")

        collected: List[EnvironmentalObservation] = []
        errors: List[str] = []
        for scene in scenes:
            try:
                collected.extend(
                    await provider.retrieve(lat, lon, scene.scene_id, location_name)
                )
            except Exception as exc:
                errors.append(f"{scene.scene_id}: {exc}")
        if errors and not collected:
            raise RuntimeError(
                f"All satellite retrievals failed: {'; '.join(errors)}"
            )
        collected = self._attach_location_id(collected, location_id)
        return self.repo.create_many(collected)

    # ------------------------------------------------------------------
    # Legacy snapshot derivation (API compatibility only)
    # ------------------------------------------------------------------
    @staticmethod
    def derive_reading_payload(
        lat: float,
        lon: float,
        location_name: str,
        weather_observations: List[EnvironmentalObservation],
        air_quality_observations: List[EnvironmentalObservation],
    ):
        """Derive the flattened legacy reading dict from canonical observations."""
        from app.core.aqi import calculate_overall_aqi
        from app.services.providers.openaq_provider import CANONICAL_UNITS

        payload: Dict[str, Any] = {
            "location_name": location_name,
            "lat": lat,
            "lon": lon,
            "source": "openweather",
        }
        for obs in weather_observations:
            if obs.variable in (
                "temperature", "feels_like", "humidity", "pressure",
                "wind_speed", "wind_direction",
            ):
                payload[obs.variable] = obs.value

        pollutants = {
            o.variable: o.value
            for o in air_quality_observations
            if o.variable in CANONICAL_UNITS and o.value is not None
        }
        if pollutants:
            aqi_record = calculate_overall_aqi(
                pollutants,
                units={o.variable: o.unit for o in air_quality_observations
                       if o.variable in CANONICAL_UNITS},
                averaging_periods={o.variable: o.averaging_period
                                   for o in air_quality_observations},
                allow_nonstandard_averaging=True,
            )
            payload.update(
                {
                    "source": "openaq",
                    "aqi": aqi_record["aqi"],
                    "aqi_methodology": aqi_record,
                    **{v: pollutants.get(v) for v in CANONICAL_UNITS},
                }
            )
            return payload
        return payload if weather_observations else None
