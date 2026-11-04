# src/solaredge_mcp/config.py
"""Settings loaded from environment / .env file (Monitoring API V2, OAuth Site Access)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic import ValidationError as PydanticValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from .errors import ConfigError

DEFAULT_BASE_URL = "https://monitoringapi.solaredge.com/v2"
DEFAULT_TOKEN_URL = "https://monitoringapi.solaredge.com/v2/oauth2/token"
DEFAULT_AUTHORIZE_URL = "https://connect.solaredge.com/authorize"
DEFAULT_TOKEN_FILE = "~/.config/solaredge-mcp/token.json"

V1_RETIRED_MESSAGE = (
    "SOLAREDGE_API_KEY is set, but the SolarEdge Monitoring API V1 (API-key access) "
    "was retired on 2026-11-03. Version 2 of this server uses the Monitoring API V2 "
    "with OAuth Site Access: create a Site Access app on developer.solaredge.com, set "
    "SOLAREDGE_CLIENT_ID and SOLAREDGE_CLIENT_SECRET, remove SOLAREDGE_API_KEY and "
    "run `solaredge-mcp auth`."
)


class Settings(BaseSettings):
    """Runtime configuration (``SOLAREDGE_`` prefix, case-insensitive, ``.env`` supported)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="SOLAREDGE_",
        case_sensitive=False,
        extra="ignore",
    )

    client_id: str | None = None
    client_secret: SecretStr | None = None
    site_id: int | None = None
    redirect_uri: str = "http://localhost"
    base_url: str = DEFAULT_BASE_URL
    token_url: str = DEFAULT_TOKEN_URL
    authorize_url: str = DEFAULT_AUTHORIZE_URL
    daily_request_limit: int = Field(default=60, ge=1)
    request_timeout: float = 30.0
    token_store: Literal["keyring", "file"] = "keyring"
    keyring_service: str = "unofficial-solaredge-mcp"
    keyring_username: str = "refresh_token"
    token_file: Path = Path(DEFAULT_TOKEN_FILE)

    # Only read to detect a leftover V1 configuration; never sent anywhere.
    api_key: SecretStr | None = Field(default=None, repr=False)

    @field_validator("token_file", mode="after")
    @classmethod
    def _expand_token_file(cls, value: Path) -> Path:
        return value.expanduser()

    @field_validator("client_id", mode="after")
    @classmethod
    def _blank_to_none(cls, value: str | None) -> str | None:
        return value or None

    def require_oauth(self) -> None:
        """Raise ConfigError unless OAuth client credentials are configured."""
        secret = self.client_secret.get_secret_value() if self.client_secret else ""
        if self.client_id and secret:
            return
        if self.api_key is not None and self.api_key.get_secret_value():
            raise ConfigError(V1_RETIRED_MESSAGE, {"fields": ["client_id", "client_secret"]})
        missing = [
            name
            for name, present in (("client_id", self.client_id), ("client_secret", secret))
            if not present
        ]
        raise ConfigError(
            "Missing OAuth configuration. Set SOLAREDGE_CLIENT_ID and "
            "SOLAREDGE_CLIENT_SECRET (from your Site Access app on "
            "developer.solaredge.com) in .env or the environment.",
            {"fields": missing},
        )

    def require_site_id(self) -> int:
        if self.site_id is None:
            raise ConfigError(
                "Missing SOLAREDGE_SITE_ID. `solaredge-mcp auth` prints the site ID "
                "granted during consent.",
                {"fields": ["site_id"]},
            )
        return self.site_id


def get_settings() -> Settings:
    """Build Settings and check the OAuth credentials, surfacing problems as ConfigError."""
    try:
        settings = Settings()
    except PydanticValidationError as exc:
        fields = [".".join(str(p) for p in err["loc"]) for err in exc.errors()]
        raise ConfigError(
            "Invalid configuration. Check the SOLAREDGE_* variables in .env or the "
            "environment.",
            {"fields": fields},
        ) from exc
    settings.require_oauth()
    return settings
