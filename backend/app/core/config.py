import os
import re
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[3]

ENV_FILES = {
    "development": ".env",
    "testing": ".env.testing",
    "staging": ".env.staging",
    "production": ".env.production",
}


class Settings(BaseSettings):
    APP_NAME: str = "AetherLab API"
    APP_ENV: str = "development"
    DEBUG: bool = False

    DATABASE_URL: str
    SECRET_KEY: str
    REDIS_URL: str = "redis://localhost:6379/0"
    POSTGRES_PASSWORD: str = ""
    REDIS_PASSWORD: str = ""

    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    # Refresh tokens live longer than access tokens and are rotated on use.
    # Default is 7 days (10080 minutes).
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 10080

    # External data-provider API keys (optional; ingestion only works when set).
    OPENWEATHER_API_KEY: str = ""
    OPENAQ_API_KEY: str = ""

    # Email verification delivery. When RESEND_API_KEY is empty the console
    # provider is used (emails are logged + captured in an in-memory outbox).
    RESEND_API_KEY: str = ""
    EMAIL_FROM: str = "AetherLab <no-reply@aetherlab.app>"
    # Base URL used in verification links emailed to users.
    FRONTEND_BASE_URL: str = "http://localhost:3000"
    # Set the Secure attribute on auth cookies (enable behind HTTPS / prod).
    COOKIE_SECURE: bool = False

    # TTL (seconds) for cached external-provider responses. Prevents redundant
    # paid API calls for repeated/nearby coordinate requests.
    PROVIDER_CACHE_TTL_SECONDS: int = 900

    # Copernicus Data Space Ecosystem credentials (Sentinel-5P NO2 extraction).
    # Catalogue search/metadata work without them.
    COPERNICUS_USERNAME: str = ""
    COPERNICUS_PASSWORD: str = ""

    # LLM configuration. OpenRouter hosts free Nemotron models and is preferred
    # when its API key is present. LLM_MODEL overrides the default model.
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_SITE_URL: str = "https://aetherlab.app"
    LLM_MODEL: str = "nvidia/nemotron-4-340b-base"
    # Smaller / free model used when the primary LLM model fails after retries.
    # Leave empty to use the provider's built-in fallback (e.g. gpt-4o-mini).
    LLM_FALLBACK_MODEL: str = ""

    # ----------------------------------------------------------------------------
    # FLOWER (Celery monitor) -- basic-auth credentials. Flower exposes task
    # control (revoke/retry/rate-limit); unauthenticated Flower in staging or
    # production is a remote job-control endpoint. The compose file passes these
    # through so `flower --basic_auth=user:pass` is always enforced.
    # ----------------------------------------------------------------------------
    FLOWER_USER: str = "admin"
    FLOWER_PASSWORD: str = ""

    # Optional CORS / server configuration.
    CORS_ORIGINS: list[str] = []

    # Observability — Sentry error & performance monitoring. Leaving SENTRY_DSN
    # empty disables reporting entirely (init_sentry is a no-op).
    SENTRY_DSN: str = ""
    SENTRY_RELEASE: str = ""
    # Performance monitoring sample rate (0.0 = disabled). Tune in prod, e.g. 0.1.
    SENTRY_TRACES_SAMPLE_RATE: float = 0.0
    SENTRY_SEND_DEFAULT_PII: bool = False

    # Object storage for satellite products / large rasters (S3-compatible).
    # PostgreSQL holds metadata + provenance + results; the object store holds
    # GeoTIFF/NetCDF assets. Empty values disable object storage entirely.
    OBJECT_STORE_ENDPOINT: str = ""
    OBJECT_STORE_BUCKET: str = ""
    OBJECT_STORE_ACCESS_KEY: str = ""
    OBJECT_STORE_SECRET_KEY: str = ""
    OBJECT_STORE_REGION: str = ""
    OBJECT_STORE_SECURE: bool = True

    # Flower (Celery monitor) basic-auth credentials. Flower exposes task
    # control (revoke/retry/rate-limit); the compose file enforces
    # --basic_auth from these values so Flower is never unauthenticated.
    FLOWER_USER: str = "admin"
    FLOWER_PASSWORD: str = ""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        case_sensitive=True,
        extra="ignore",
    )

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._validate_secret_key()
        self._validate_required_settings()
        self._validate_security_environment()
        self._validate_infrastructure_passwords()

    def _validate_secret_key(self) -> None:
        if len(self.SECRET_KEY) < 32:
            raise ValueError(
                "SECRET_KEY must be at least 32 characters long for security"
            )
        if self.SECRET_KEY == "change_this_to_a_long_random_secret":
            raise ValueError(
                "SECRET_KEY must be changed from the default value"
            )

    def _validate_required_settings(self) -> None:
        if not self.DATABASE_URL:
            raise ValueError("DATABASE_URL is required and cannot be empty")

    def _validate_security_environment(self) -> None:
        if self.APP_ENV in ("staging", "production"):
            if not self.COOKIE_SECURE:
                raise ValueError(
                    "COOKIE_SECURE=true is required when APP_ENV=staging "
                    "or APP_ENV=production"
                )

    def _validate_infrastructure_passwords(self) -> None:
        url_safe = re.compile(r"^[A-Za-z0-9_-]+$")
        for name, value in (
            ("POSTGRES_PASSWORD", self.POSTGRES_PASSWORD),
            ("REDIS_PASSWORD", self.REDIS_PASSWORD),
        ):
            if value and not url_safe.fullmatch(value):
                raise ValueError(
                    f"{name} may contain only letters, digits, '-' and '_' "
                    "because it is interpolated into service URLs"
                )


def _env_file_for(app_env: str) -> Path:
    """Resolve the correct env file for a given environment."""
    filename = ENV_FILES.get(app_env, ".env")
    candidate = BASE_DIR / filename
    return candidate if candidate.exists() else BASE_DIR / ".env"


def get_settings() -> Settings:
    """Build settings, honouring an explicit APP_ENV environment variable so
    that tests and deployment can select their configuration."""

    base_env = BASE_DIR / ".env"

    # Determine the environment, preferring an explicit env var but otherwise
    # reading APP_ENV from the base .env file.
    app_env = os.getenv("APP_ENV")
    if not app_env and base_env.exists():
        for line in base_env.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("APP_ENV="):
                app_env = stripped.split("=", 1)[1].strip().strip('"').strip("'")
                break
    app_env = app_env or "development"

    env_file = _env_file_for(app_env)

    kwargs: dict = {}
    if env_file.exists():
        kwargs["_env_file"] = env_file

    # Allow direct environment overrides to take precedence (pydantic does this
    # automatically for values already in os.environ).
    return Settings(**kwargs)


settings = get_settings()
