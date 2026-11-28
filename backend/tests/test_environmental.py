"""Tests for the environmental data ingestion feature.

These tests exercise the persistence + querying layer and the API endpoints
using the in-memory SQLite database shared with the app's dependency override.
External HTTP calls to OpenWeather/OpenAQ are avoided by testing the pure
payload transforms directly.
"""
import pytest
from sqlalchemy.orm import sessionmaker

from app.models.monitored_location import MonitoredLocation
from app.models.user import User
from app.services.environmental_service import EnvironmentalService
from tests.conftest import register_and_verify


def seed_readings(
    db_session,
    location_name="Delhi",
    count=3,
    user_id=None,
    lat=28.61,
    lon=77.21,
):
    db_session.add(
        MonitoredLocation(
            name=location_name,
            latitude=lat,
            longitude=lon,
            user_id=user_id,
        )
    )
    db_session.flush()
    svc = EnvironmentalService(db_session)
    for i in range(count):
        svc.save_reading(
            {
                "location_name": location_name,
                "lat": lat,
                "lon": lon,
                "temperature": 30.0 + i,
                "humidity": 60 + i,
                "aqi": 100 + i,
                "source": "openweather" if i % 2 == 0 else "openaq",
            }
        )
    return db_session


@pytest.fixture
def auth_headers(client):
    token, _ = register_and_verify(client, "environmental@example.com")
    return {"Authorization": f"Bearer {token}"}


class TestRepositoryPersistence:
    def test_create_filters_unknown_keys(self, db_session):
        svc = EnvironmentalService(db_session)
        reading = svc.save_reading(
            {
                "location_name": "Mumbai",
                "lat": 19.0,
                "lon": 72.8,
                "temperature": 28.0,
                "source": "openweather",
                "bogus_extra_key": "should be dropped",
            }
        )
        assert reading is not None
        assert reading.location_name == "Mumbai"
        assert reading.temperature == 28.0
        assert not hasattr(reading, "bogus_extra_key")

    def test_save_reading_skips_error_payloads(self, db_session):
        svc = EnvironmentalService(db_session)
        assert svc.save_reading({"error": "OPENWEATHER_API_KEY not set"}) is None

    def test_get_latest_and_historical(self, db_session):
        seed_readings(db_session)
        svc = EnvironmentalService(db_session)

        latest = svc.get_latest_readings("Delhi", owner_id=1, limit=10)
        assert len(latest) == 3
        # Newest-first ordering.
        assert latest[0].aqi == max(r.aqi for r in latest)

        historical = svc.get_historical_readings(
            "Delhi", owner_id=1, hours=24
        )
        assert len(historical) == 3

    def test_geofence(self, db_session):
        seed_readings(db_session)
        svc = EnvironmentalService(db_session)

        nearby = svc.repo.get_by_geofence(28.61, 77.21, 5, 1)
        assert len(nearby) == 3
        assert svc.repo.get_by_geofence(0.0, 0.0, 5, 1) == []


class TestAQICalculation:
    """Backwards-compatibility checks — the real methodology lives in
    app/core/aqi.py and has its own dedicated suite in test_aqi.py."""

    def test_service_uses_epa_breakpoint_method(self):
        from app.core.aqi import calculate_overall_aqi

        # PM2.5 150 ug/m3 -> sub-index ~125 dominates.
        record = calculate_overall_aqi({"pm25": 150.0, "pm10": 40.0})
        assert record["aqi"] == calculate_overall_aqi({"pm25": 150.0})["aqi"]
        assert record["aqi"] > 100
        # No usable pollutants -> no value.
        assert calculate_overall_aqi({})["aqi"] is None


class TestWeatherNoKey:
    def test_fetch_weather_without_key_returns_error(self):
        import asyncio

        from app.services.providers.openweather_provider import OpenWeatherProvider

        svc = EnvironmentalService.__new__(EnvironmentalService)
        svc.weather_provider = OpenWeatherProvider("")
        result = asyncio.run(svc.fetch_weather(1.0, 2.0, "X"))
        assert result == {"error": "OPENWEATHER_API_KEY not set"}

    def test_fetch_air_quality_without_key_returns_error(self):
        import asyncio

        from app.services.providers.openaq_provider import OpenAQProvider

        svc = EnvironmentalService.__new__(EnvironmentalService)
        svc.air_quality_provider = OpenAQProvider("")
        result = asyncio.run(svc.fetch_air_quality(1.0, 2.0, "X"))
        assert result == {"error": "OPENAQ_API_KEY not set"}


class TestEndpoints:
    def test_latest_no_data_returns_empty_list(self, client, auth_headers):
        resp = client.get(
            "/api/v1/environmental/latest",
            params={"location_name": "Delhi"},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        assert resp.json() == []

    def test_latest_with_data(self, client, db_session, auth_headers):
        seed_readings(db_session)
        resp = client.get(
            "/api/v1/environmental/latest",
            params={"location_name": "Delhi"},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert len(body) == 3
        # First row is the most recent.
        assert body[0]["aqi"] == max(r["aqi"] for r in body)
        assert body[0]["source"] in {"openweather", "openaq"}

    def test_historical_with_data(self, client, db_session, auth_headers):
        seed_readings(db_session)
        resp = client.get(
            "/api/v1/environmental/historical",
            params={"location_name": "Delhi", "hours": 24},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        assert len(resp.json()) == 3

    def test_reading_by_id(self, client, db_session, auth_headers):
        seed_readings(db_session)
        # Grab a known id from the DB.
        svc = EnvironmentalService(db_session)
        reading = svc.get_latest_readings("Delhi", owner_id=1, limit=1)[0]
        resp = client.get(
            f"/api/v1/environmental/readings/{reading.id}",
            headers=auth_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["id"] == reading.id
        assert "temperature" in resp.json()

    def test_reading_not_found(self, client, auth_headers):
        resp = client.get(
            "/api/v1/environmental/readings/99999",
            headers=auth_headers,
        )
        assert resp.status_code == 404

    def test_latest_missing_location_query_is_validated(
        self, client, auth_headers
    ):
        resp = client.get(
            "/api/v1/environmental/latest",
            headers=auth_headers,
        )
        assert resp.status_code == 422

    @pytest.mark.parametrize(
        ("path", "params"),
        [
            ("/api/v1/environmental/latest", {"location_name": "Delhi"}),
            ("/api/v1/environmental/historical", {"location_name": "Delhi"}),
            ("/api/v1/environmental/readings/1", None),
            ("/api/v1/environmental/", {"lat": 0, "lon": 0}),
        ],
    )
    def test_anonymous_environmental_reads_are_denied(
        self, client, path, params
    ):
        response = client.get(path, params=params)
        assert response.status_code == 401

    def test_other_users_cannot_read_private_observations(
        self, client, db_session
    ):
        token_a, payload_a = register_and_verify(client, "owner-a@example.com")
        token_b, _ = register_and_verify(client, "owner-b@example.com")
        owner_a = db_session.query(User).filter_by(email=payload_a["email"]).one()
        seed_readings(
            db_session,
            location_name="Private site",
            user_id=owner_a.id,
            lat=10.0,
            lon=20.0,
        )
        from app.models.environmental_reading import EnvironmentalReading

        private_reading = (
            db_session.query(EnvironmentalReading)
            .filter_by(location_name="Private site")
            .first()
        )
        headers_a = {"Authorization": f"Bearer {token_a}"}
        headers_b = {"Authorization": f"Bearer {token_b}"}

        latest = client.get(
            "/api/v1/environmental/latest",
            params={"location_name": "Private site"},
            headers=headers_b,
        )
        historical = client.get(
            "/api/v1/environmental/historical",
            params={"location_name": "Private site"},
            headers=headers_b,
        )
        by_id = client.get(
            f"/api/v1/environmental/readings/{private_reading.id}",
            headers=headers_b,
        )
        nearby = client.get(
            "/api/v1/environmental/",
            params={"lat": 10.0, "lon": 20.0, "radius_km": 5},
            headers=headers_b,
        )

        assert latest.status_code == historical.status_code == nearby.status_code == 200
        assert latest.json() == historical.json() == nearby.json() == []
        assert by_id.status_code == 404

        own = client.get(
            "/api/v1/environmental/latest",
            params={"location_name": "Private site"},
            headers=headers_a,
        )
        assert own.status_code == 200
        assert len(own.json()) == 3

    def test_ambiguous_legacy_location_is_not_exposed(
        self, client, db_session
    ):
        token_a, payload_a = register_and_verify(client, "owner-a@example.com")
        token_b, payload_b = register_and_verify(client, "owner-b@example.com")
        owner_a = db_session.query(User).filter_by(email=payload_a["email"]).one()
        owner_b = db_session.query(User).filter_by(email=payload_b["email"]).one()
        seed_readings(
            db_session,
            location_name="Shared metadata",
            user_id=owner_a.id,
            lat=10.0,
            lon=20.0,
        )
        db_session.add(
            MonitoredLocation(
                name="Shared metadata",
                latitude=10.0,
                longitude=20.0,
                user_id=owner_b.id,
            )
        )
        db_session.commit()

        response_a = client.get(
            "/api/v1/environmental/latest",
            params={"location_name": "Shared metadata"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        response_b = client.get(
            "/api/v1/environmental/latest",
            params={"location_name": "Shared metadata"},
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert response_a.status_code == response_b.status_code == 200
        assert response_a.json() == response_b.json() == []
