# src/solaredge_mcp/config.py
"""Settings loaded from environment / .env file."""

from __future__ import annotations

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration.

    Reads the project's existing `.env` keys (`api_key`, `anlagen_id`) and also
    accepts `SOLAREDGE_API_KEY` / `SOLAREDGE_SITE_ID` aliases.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        populate_by_name=True,
        extra="ignore",
    )

    api_key: str = Field(
        validation_alias=AliasChoices("api_key", "SOLAREDGE_API_KEY")
    )
    site_id: int = Field(
        validation_alias=AliasChoices("anlagen_id", "SOLAREDGE_SITE_ID")
    )
    base_url: str = Field(
        default="https://monitoringapi.solaredge.com",
        validation_alias=AliasChoices("base_url", "SOLAREDGE_BASE_URL"),
    )
    daily_request_limit: int = 300
    request_timeout: float = 30.0


def get_settings() -> Settings:
    """Build a Settings instance (raises pydantic ValidationError if incomplete)."""
    return Settings()
