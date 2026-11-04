# tests/test_config.py
import pytest

from solaredge_mcp.config import Settings, get_settings
from solaredge_mcp.errors import ConfigError

from .conftest import CLIENT_SECRET


def test_defaults(monkeypatch):
    monkeypatch.setenv("SOLAREDGE_CLIENT_ID", "cid")
    monkeypatch.setenv("SOLAREDGE_CLIENT_SECRET", "secret")
    s = get_settings()
    assert s.base_url == "https://monitoringapi.solaredge.com/v2"
    assert s.token_url == "https://monitoringapi.solaredge.com/v2/oauth2/token"
    assert s.redirect_uri == "http://localhost"
    assert s.daily_request_limit == 60
    assert s.token_store == "keyring"
    assert s.keyring_service == "unofficial-solaredge-mcp"
    assert s.keyring_username == "refresh_token"
    assert str(s.token_file).endswith(".config/solaredge-mcp/token.json")
    assert "~" not in str(s.token_file)
    assert s.site_id is None


def test_env_overrides(monkeypatch):
    for k, v in {
        "SOLAREDGE_CLIENT_ID": "cid", "SOLAREDGE_CLIENT_SECRET": "secret",
        "SOLAREDGE_SITE_ID": "4265917", "SOLAREDGE_KEYRING_SERVICE": "SOLAREDGE_REFRESH_TOKEN",
        "SOLAREDGE_KEYRING_USERNAME": "agenticos", "SOLAREDGE_TOKEN_STORE": "file",
        "SOLAREDGE_DAILY_REQUEST_LIMIT": "100",
    }.items():
        monkeypatch.setenv(k, v)
    s = get_settings()
    assert s.site_id == 4265917
    assert (s.keyring_service, s.keyring_username) == ("SOLAREDGE_REFRESH_TOKEN", "agenticos")
    assert s.token_store == "file"
    assert s.daily_request_limit == 100


def test_dotenv_file_still_supported(tmp_path):
    (tmp_path / ".env").write_text("SOLAREDGE_CLIENT_ID=cid\nSOLAREDGE_CLIENT_SECRET=sec\nSOLAREDGE_SITE_ID=7\n")
    s = get_settings()
    assert s.client_id == "cid" and s.site_id == 7


def test_missing_credentials_raise_config_error():
    with pytest.raises(ConfigError) as excinfo:
        get_settings()
    assert "SOLAREDGE_CLIENT_ID" in str(excinfo.value)
    assert set(excinfo.value.details["fields"]) == {"client_id", "client_secret"}


def test_only_v1_api_key_mentions_retirement(monkeypatch):
    monkeypatch.setenv("SOLAREDGE_API_KEY", "OLD-V1-KEY")
    with pytest.raises(ConfigError) as excinfo:
        get_settings()
    msg = str(excinfo.value)
    assert "V1" in msg and "2026-11-03" in msg and "solaredge-mcp auth" in msg
    assert "OLD-V1-KEY" not in msg


def test_secret_not_in_repr():
    s = Settings(_env_file=None, client_id="cid", client_secret=CLIENT_SECRET)
    assert CLIENT_SECRET not in repr(s)
    assert CLIENT_SECRET not in str(s.model_dump())


def test_require_site_id():
    s = Settings(_env_file=None, client_id="cid", client_secret="x")
    with pytest.raises(ConfigError, match="SOLAREDGE_SITE_ID"):
        s.require_site_id()


def test_invalid_token_store_value(monkeypatch):
    monkeypatch.setenv("SOLAREDGE_CLIENT_ID", "cid")
    monkeypatch.setenv("SOLAREDGE_CLIENT_SECRET", "secret")
    monkeypatch.setenv("SOLAREDGE_TOKEN_STORE", "vault")
    with pytest.raises(ConfigError):
        get_settings()
