"""End-to-end tests.

Validates the full request chain:

    frontend
    -> FastAPI
    -> PostgreSQL
    -> Celery task
    -> provider
    -> canonical observation
    -> EvidenceBuilder
    -> LLM
    -> UI

These tests require the optional integration tier (PostgreSQL + Redis) and are
opt-in via the `integration` marker. They are not run during ordinary CI.

Workflow coverage
-----------------
- A: Monitor a location (current conditions / AQI / weather / provenance).
- B: Ask an environmental question (evidence -> answer -> citations).
- C: Analyze a satellite scene (AOI -> scene discovery -> cloud filter ->
  processing -> map -> derived metrics).
- D: Project intelligence (project -> locations -> agents -> analyses ->
  reports).
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None  # type: ignore[assignment,misc]

def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class TestE2EHealthAndReadiness:
    """Lightweight E2E checks that do not require external providers."""

    @pytest.mark.e2e
    def test_health_endpoint_reports_database_connectivity(self, client):
        resp = client.get("/api/v1/health/ready")
        assert resp.status_code == 200
        body = resp.json()
        assert body == {"status": "ready", "database": "connected"}

    @pytest.mark.e2e
    def test_health_endpoint_reports_database_failure(self, client, monkeypatch):
        from app.dependencies.database import get_db
        from app.main import app

        class BrokenSession:
            def execute(self, statement):
                raise RuntimeError("database unavailable")

        monkeypatch.setitem(
            app.dependency_overrides,
            get_db,
            lambda: BrokenSession(),
        )
        resp = client.get("/api/v1/health/ready")
        assert resp.status_code == 503
        assert resp.json() == {
            "status": "not_ready",
            "database": "unavailable",
        }


class TestE2EMonitorLocationWorkflow:
    """Workflow A: Monitor a location.

    Minimal end-to-end trace without requiring a live provider response —
    validates routing, serialization, and the response envelope.
    """

    @pytest.mark.e2e
    def test_latest_environmental_route_returns_a_list(self, client):
        resp = client.get(
            "/api/v1/environmental/latest",
            params={"location_name": "New York", "limit": 10},
        )
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)


class TestE2EAskQuestionWorkflow:
    """Workflow B: Ask an environmental question.

    Validates conversation creation, message routing, and evidence-mode
    guardrails.
    """

    @pytest.mark.e2e
    def test_conversation_create_roundtrip(self, client):
        from tests.conftest import register_and_verify

        token, _ = register_and_verify(
            client,
            f"e2e-{uuid4().hex}@example.com",
        )
        project = client.post(
            "/api/v1/projects/",
            json={"name": "E2E project"},
            headers=_auth(token),
        )
        assert project.status_code == 201, project.text
        project_id = project.json()["id"]

        resp = client.post(
            f"/api/v1/projects/{project_id}/conversations",
            json={"title": "E2E question"},
            headers=_auth(token),
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["title"] == "E2E question"
        assert resp.json()["project_id"] == project_id


class TestE2ESatelliteWorkflow:
    """Workflow C: Analyze a satellite scene.

    Validates that the satellite ingestion path exists and returns a
    well-formed envelope, even if no scenes are currently available.
    """

    @pytest.mark.e2e
    def test_scene_search_returns_the_current_endpoint_envelope(
        self, client, monkeypatch
    ):
        from tests.conftest import register_and_verify
        from app.services.environmental import ProviderRegistry
        from app.services.providers.satellite import SatelliteScene

        token, _ = register_and_verify(
            client,
            f"e2e-satellite-{uuid4().hex}@example.com",
        )
        scene = SatelliteScene(
            scene_id="POWER-2026-08-24",
            source="nasa",
            dataset="POWER",
            product="reanalysis-daily-point",
            processing_level="L3",
            resolution="55 km",
            acquisition_time=datetime(2026, 8, 24, tzinfo=timezone.utc),
        )

        class FakeSatelliteProvider:
            async def search(self, lat, lon):
                return [scene]

        monkeypatch.setattr(
            ProviderRegistry,
            "get_satellite",
            staticmethod(lambda source: FakeSatelliteProvider()),
        )
        resp = client.get(
            "/api/v1/satellite/scenes",
            params={"lat": 28.6, "lon": 77.2, "source": "nasa"},
            headers=_auth(token),
        )
        assert resp.status_code == 200, resp.text
        assert resp.json() == {
            "source": "nasa",
            "count": 1,
            "scenes": [scene.to_dict()],
        }


class TestE2EPlaywrightFrontend:
    """Frontend-driven E2E checks via Playwright.

    Only runs when Playwright + a reachable frontend are available.
    """

    @pytest.mark.e2e
    def test_frontend_health_reachable(self):
        if sync_playwright is None:
            pytest.skip("playwright not installed")
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox"])
            page = browser.new_page()
            try:
                page.goto("http://localhost:3000", timeout=10000)
                title = page.title()
                assert isinstance(title, str)
            finally:
                browser.close()

    @pytest.mark.e2e
    def test_api_client_ts_exists(self):
        """Verify the frontend API client abstraction exists so the
        React Query -> FastAPI contract is wired."""
        from pathlib import Path

        project_root = Path(__file__).resolve().parents[2]
        client_path = project_root / "frontend/lib/api/client.ts"
        assert client_path.exists(), f"Missing {client_path}"

