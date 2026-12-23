"""Backend settings, read from environment variables (see .env.example)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://polymath:polymath@postgres:5432/polymath"
    redis_url: str = "redis://redis:6379/0"

    default_provider: str = "anthropic"
    # Mock mode: serve the FakeProvider (no keys, no cost) and make it the default. For UI work and demos.
    mock_mode: bool = False
    anthropic_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    openai_compat_base_url: str | None = None
    openai_compat_api_key: SecretStr | None = None
    providers_config: Path = APP_DIR / "providers.yaml"

    youtube_api_key: SecretStr | None = None
    search_api_provider: str | None = None
    search_api_key: SecretStr | None = None

    token_hash_secret: SecretStr = Field(min_length=32)
    max_build_tokens: int | None = None
    max_concurrent_builds_per_token: int = Field(default=2, ge=1)
    # Queued plus running builds per token; POST /v1/builds answers rate_limited beyond it.
    max_pending_builds_per_token: int = Field(default=10, ge=1)
    # Intake, placement and other direct AI calls per token per minute (sliding window, per API process).
    ai_requests_per_minute: int = Field(default=30, ge=1)
    min_client_version: str = "0.1.0"

    apns_key_id: str | None = None
    apns_team_id: str | None = None
    apns_key_path: Path | None = None
    apns_topic: str | None = None

    package_retention_days: int = 30
    public_base_url: str | None = None  # printed in token QR codes
    sentry_dsn: str | None = None
    log_level: str = "info"

    @field_validator("*", mode="before")
    @classmethod
    def _empty_is_unset(cls, value: Any) -> Any:
        # `FOO=` in a .env file means "not set", not "set to an empty string".
        return None if value == "" else value


@lru_cache
def get_settings() -> Settings:
    return Settings()  # values come from the environment
