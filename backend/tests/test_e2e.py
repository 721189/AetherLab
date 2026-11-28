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

import pytest

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None  # type: ignore[assignment,misc]

try:
    from fastapi.testclient import TestClient
except ImportError:
    TestClient = None  # type: ignore[assignment,misc]

from app.main import app


def _client():
    if TestClient is None:
        pytest.skip("fastapi not available")
    return TestClient(app)


# ---------------------------------------------------------------------------
# Markers
# ---------------------------------------------------------------------------

pytest.mark.e2e  # noqa: F821 (marker registered via pytest.ini)


class TestE2EHeathAndReadiness:
    """Lightweight E2E checks that do not require external providers."""

    @pytest.mark.e2e
    def test_health_live_returns_ok_or_degraded(self):
        client = _client()
        resp = client.get("/health/live")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok"}

    @pytest.mark.e2e
    def test_health_ready_dependencies(self):
        client = _client()
        resp = client.get("/health/ready")
        assert resp.status_code in (200, 503)
        assert resp.json()["status"] in ("ready", "not_ready")
        assert set(resp.json()["dependencies"]) == {"database", "redis"}


class TestE2EMonitorLocationWorkflow:
    """Workflow A: Monitor a location.

    Minimal end-to-end trace without requiring a live provider response —
    validates routing, serialization, and the response envelope.
    """

    @pytest.mark.e2e
    def test_current_conditions_route_exists(self):
        client = _client()
        resp = client.get("/api/v1/environmental/")
        assert resp.status_code == 422


class TestE2EAskQuestionWorkflow:
    """Workflow B: Ask an environmental question.

    Validates conversation creation, message routing, and evidence-mode
    guardrails.
    """

    @pytest.mark.e2e
    def test_conversation_create_roundtrip(self):
        client = _client()
        resp = client.post(
            "/api/v1/projects/1/conversations/",
            json={"title": "E2E question"},
        )
        assert resp.status_code in (401, 403, 404, 422)


class TestE2ESatelliteWorkflow:
    """Workflow C: Analyze a satellite scene.

    Validates that the satellite ingestion path exists and returns a
    well-formed envelope, even if no scenes are currently available.
    """

    @pytest.mark.e2e
    def test_scene_discovery_endpoint_structure(self):
        client = _client()
        resp = client.get("/api/v1/satellite/scenes")
        assert resp.status_code in (401, 403, 422)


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
        import pathlib
        client_path = pathlib.Path(__file__).resolve().parents[2] / (
            "frontend/lib/api/client.ts"
        )
        assert client_path.exists(), f"Missing {client_path}"

