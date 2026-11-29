"""Tests for the security-hardening batch (items 11-20 review)."""

import re
from pathlib import Path

import pytest

from tests.conftest import register_and_verify


class TestComposeRedisContract:
    def test_redis_dependent_services_use_authenticated_url(self):
        compose_path = (
            Path(__file__).resolve().parents[2]
            / "docker"
            / "docker-compose.yml"
        )
        compose = compose_path.read_text()
        service_blocks = re.split(r"(?m)^  (?=[a-z][a-z0-9_-]*:\s*$)", compose)
        redis_urls = {}
        for block in service_blocks:
            service = re.match(r"([a-z][a-z0-9_-]*):", block)
            if service is None:
                continue
            redis_url = re.search(
                r"(?m)^      REDIS_URL:\s*(\S+)\s*$", block
            )
            if redis_url:
                redis_urls[service.group(1)] = redis_url.group(1)

        expected_url = "redis://:${REDIS_PASSWORD}@redis:6379/0"
        assert redis_urls == {
            "api": expected_url,
            "worker": expected_url,
            "beat": expected_url,
            "flower": expected_url,
        }


def auth(token):
    return {"Authorization": f"Bearer {token}"}


class TestSecurityEnvironment:
    @pytest.mark.parametrize("app_env", ["staging", "production"])
    def test_secure_cookies_required_outside_development(self, app_env):
        from app.core.config import Settings

        with pytest.raises(ValueError, match="COOKIE_SECURE=true"):
            Settings(
                APP_ENV=app_env,
                DATABASE_URL="sqlite:///./security.db",
                SECRET_KEY="a" * 32,
                COOKIE_SECURE=False,
            )

    def test_secure_cookies_may_be_disabled_in_development(self):
        from app.core.config import Settings

        settings = Settings(
            APP_ENV="development",
            DATABASE_URL="sqlite:///./security.db",
            SECRET_KEY="a" * 32,
            COOKIE_SECURE=False,
        )
        assert settings.COOKIE_SECURE is False

    @pytest.mark.parametrize(
        ("field", "password"),
        [
            ("POSTGRES_PASSWORD", "p@ssword"),
            ("POSTGRES_PASSWORD", "p:ssword"),
            ("REDIS_PASSWORD", "red#pass"),
            ("REDIS_PASSWORD", "red/pass"),
        ],
    )
    def test_infrastructure_passwords_reject_url_reserved_chars(
        self, field, password
    ):
        from app.core.config import Settings

        kwargs = {
            "APP_ENV": "development",
            "DATABASE_URL": "sqlite:///./security.db",
            "SECRET_KEY": "a" * 32,
            field: password,
        }
        with pytest.raises(ValueError, match="letters, digits"):
            Settings(**kwargs)

    @pytest.mark.parametrize(
        ("field", "password"),
        [
            ("POSTGRES_PASSWORD", "db_password-123"),
            ("REDIS_PASSWORD", "redis_password-123"),
        ],
    )
    def test_infrastructure_passwords_accept_url_safe_chars(
        self, field, password
    ):
        from app.core.config import Settings

        kwargs = {
            "APP_ENV": "development",
            "DATABASE_URL": "sqlite:///./security.db",
            "SECRET_KEY": "a" * 32,
            field: password,
        }
        assert getattr(Settings(**kwargs), field) == password


class TestImmutableIdentity:
    def test_jwt_sub_is_user_id_not_email(self, client):
        token, payload = register_and_verify(client, "alice@example.com")
        from app.core.config import settings
        from jose import jwt

        claims = jwt.decode(
            token, settings.SECRET_KEY, algorithms=["HS256"]
        )
        assert claims["sub"] == "1"  # immutable numeric ID
        assert "@" not in claims["sub"]

    def test_legacy_email_sub_is_rejected(self, client):
        """A forged email-sub token from the old scheme must not authenticate."""
        _, payload = register_and_verify(client, "alice@example.com")
        from datetime import datetime, timedelta, timezone

        from jose import jwt

        from app.core.config import settings

        stale = jwt.encode(
            {
                "sub": "alice@example.com",
                "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
            },
            settings.SECRET_KEY,
            algorithm="HS256",
        )
        resp = client.get("/api/v1/auth/me", headers=auth(stale))
        assert resp.status_code == 401


class TestBrowserLogin:
    def test_login_browser_returns_no_tokens(self, client):
        _, payload = register_and_verify(client, "alice@example.com")
        resp = client.post(
            "/api/v1/auth/login/browser",
            json={"email": payload["email"], "password": payload["password"]},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body == {"message": "Authenticated"}
        # Cookies ARE set; tokens are NOT in the response.
        assert "access_token=" in resp.headers["set-cookie"]
        assert "access_token" not in body and "refresh_token" not in body


class TestCsrfOriginCheck:
    def test_cross_site_cookie_mutation_is_rejected(self, client):
        _, payload = register_and_verify(client, "alice@example.com")
        client.post(
            "/api/v1/auth/login",
            json={"email": payload["email"], "password": payload["password"]},
        )
        evil = client.post(
            "/api/v1/projects/",
            json={"name": "csrf"},
            headers={"Origin": "https://evil.example"},
            cookies={"access_token": client.cookies.get("access_token")},
        )
        assert evil.status_code == 403
        assert evil.json()["code"] == "csrf_rejected"

    def test_first_party_origin_is_allowed(self, client):
        _, payload = register_and_verify(client, "alice@example.com")
        client.post(
            "/api/v1/auth/login",
            json={"email": payload["email"], "password": payload["password"]},
        )
        ok = client.post(
            "/api/v1/projects/",
            json={"name": "fine"},
            headers={"Origin": "http://localhost:3000"},
        )
        assert ok.status_code == 201


class TestSatelliteAPI:
    def _login(self, client):
        return register_and_verify(client, "sat@example.com")[0]

    def test_scene_search_endpoint(self, client, monkeypatch):
        from unittest.mock import AsyncMock

        from app.services.environmental import ProviderRegistry
        from app.services.providers.satellite import SatelliteScene

        provider = ProviderRegistry.get("nasa")
        monkeypatch.setattr(
            provider,
            "search",
            AsyncMock(return_value=[
                SatelliteScene(
                    scene_id="POWER-2026-08-24", source="nasa", dataset="POWER",
                    product="reanalysis-daily-point", processing_level="L3",
                    resolution="55km",
                    acquisition_time=__import__("datetime").datetime(
                        2026, 8, 24, tzinfo=__import__("datetime").timezone.utc
                    ),
                )
            ]),
        )

        token = self._login(client)
        resp = client.get(
            "/api/v1/satellite/scenes",
            params={"lat": 28.6, "lon": 77.2, "source": "nasa"},
            headers=auth(token),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["count"] == 1
        assert body["scenes"][0]["scene_id"] == "POWER-2026-08-24"

    def test_unknown_source_is_400_not_500(self, client):
        token = self._login(client)
        resp = client.get(
            "/api/v1/satellite/scenes",
            params={"lat": 0, "lon": 0, "source": "nope"},
            headers=auth(token),
        )
        assert resp.status_code == 400

    def test_requires_authentication(self, client):
        resp = client.get(
            "/api/v1/satellite/scenes", params={"lat": 0, "lon": 0}
        )
        assert resp.status_code == 401