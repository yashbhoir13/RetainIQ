"""Application configuration using Pydantic Settings."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parents[3] / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "RetainIQ"
    APP_ENV: str = "development"
    DEBUG: bool = False
    SECRET_KEY: str = "retainiq-dev-secret-change-in-production-32chars-min"
    FERNET_KEY: str = ""
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173,http://localhost:4173"

    # Defaults to local SQLite when DATABASE_URL is not set so local dev works without Docker.
    # Docker Compose and production set DATABASE_URL to postgresql+psycopg2://...
    DATABASE_URL: str = "sqlite:///./retainiq.db"

    EVENT_RETENTION_DAYS: int = 365
    API_KEY_PREFIX: str = "riq_live_"
    DEFAULT_DATA_ENVIRONMENT: str = "production"

    # PostHog (Optional)
    POSTHOG_API_KEY: str = ""
    POSTHOG_HOST: str = "https://app.posthog.com"
    POSTHOG_ENABLED: bool = False

    # Stripe (Test Mode during development)
    STRIPE_SECRET_KEY: str = ""
    STRIPE_WEBHOOK_SECRET: str = ""
    STRIPE_TEST_MODE: bool = True

    # HubSpot CRM (Optional)
    HUBSPOT_ACCESS_TOKEN: str = ""
    HUBSPOT_BASE_URL: str = "https://api.hubapi.com"

    # Background worker
    WORKER_ENABLED: bool = True
    WORKER_INTERVAL_SECONDS: int = 300

    # Initial bootstrap user
    BOOTSTRAP_ADMIN_EMAIL: str = "admin@retainiq.local"
    BOOTSTRAP_ADMIN_PASSWORD: str = "ChangeMeNow!123"
    BOOTSTRAP_ORG_NAME: str = "RetainIQ Workspace"

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")

    @property
    def ml_artifacts_dir(self) -> Path:
        p = Path(__file__).resolve().parents[2] / "ml_artifacts"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def data_dir(self) -> Path:
        p = Path(__file__).resolve().parents[2] / "data"
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
