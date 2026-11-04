# tests/conftest.py
"""Shared fixtures: isolated settings, fake token stores and a fake keyring."""

from __future__ import annotations

import os

import pytest

from solaredge_mcp.config import Settings

BASE = "https://api.test/v2"
TOKEN_URL = "https://api.test/v2/oauth2/token"
CLIENT_SECRET = "CLIENT-SECRET-VALUE"
ACCESS_TOKEN = "ACCESS-TOKEN-1"
REFRESH_TOKEN = "REFRESH-TOKEN-0"


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch, tmp_path):
    """Never pick up the developer's real SOLAREDGE_* env or .env file."""
    for key in list(os.environ):
        if key.upper().startswith("SOLAREDGE_"):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)


def make_settings(**overrides) -> Settings:
    values = dict(
        client_id="CLIENT-ID",
        client_secret=CLIENT_SECRET,
        site_id=1,
        base_url=BASE,
        token_url=TOKEN_URL,
        daily_request_limit=60,
        request_timeout=5,
        token_store="file",
    )
    values.update(overrides)
    return Settings(_env_file=None, **values)


class MemoryStore:
    """In-memory TokenStore recording every save."""

    def __init__(self, token: str | None = REFRESH_TOKEN) -> None:
        self.token = token
        self.saved: list[str] = []
        self.loads = 0

    def load(self):
        self.loads += 1
        return self.token

    def save(self, refresh_token: str) -> None:
        self.saved.append(refresh_token)
        self.token = refresh_token

    def describe(self) -> str:
        return "memory"


class FakeKeyring:
    """Minimal stand-in for the `keyring` module."""

    def __init__(self, fail: bool = False) -> None:
        self.items: dict[tuple[str, str], str] = {}
        self.fail = fail

    def get_password(self, service, username):
        if self.fail:
            raise RuntimeError("no keyring backend")
        return self.items.get((service, username))

    def set_password(self, service, username, password):
        if self.fail:
            raise RuntimeError("no keyring backend")
        self.items[(service, username)] = password
