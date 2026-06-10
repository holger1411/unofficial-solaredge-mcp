# src/solaredge_mcp/config.py
"""Settings loaded from environment / .env file."""

from __future__ import annotations

from pydantic import ValidationError as PydanticValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from .errors import ConfigError


class Settings(BaseSettings):
    """Runtime configuration.

    Reads `SOLAREDGE_API_KEY` / `SOLAREDGE_SITE_ID` (case-insensitive) from the
    environment or a local `.env` file.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="SOLAREDGE_",
        case_sensitive=False,
        extra="ignore",
    )

    api_key: str
    site_id: int
    base_url: str = "https://monitoringapi.solaredge.com"
    daily_request_limit: int = 300
    request_timeout: float = 30.0


def get_settings() -> Settings:
    """Build a Settings instance, surfacing missing/invalid config as ConfigError."""
    try:
        return Settings()
    except PydanticValidationError as exc:
        missing = [".".join(str(p) for p in err["loc"]) for err in exc.errors()]
        raise ConfigError(
            "Invalid or missing configuration. Set SOLAREDGE_API_KEY and "
            "SOLAREDGE_SITE_ID in .env or the environment.",
            {"fields": missing},
        ) from exc
