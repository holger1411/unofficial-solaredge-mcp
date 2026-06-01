# tests/test_config.py
from solaredge_mcp.config import Settings


def test_explicit_values_win():
    s = Settings(api_key="KEY123", site_id=42, base_url="https://api.test")
    assert s.api_key == "KEY123"
    assert s.site_id == 42
    assert s.base_url == "https://api.test"
    assert s.daily_request_limit == 300


def test_reads_german_env_names(monkeypatch, tmp_path):
    # No .env file in this temp dir; values come from the environment.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("api_key", "FROM_ENV")
    monkeypatch.setenv("anlagen_id", "7")
    s = Settings()
    assert s.api_key == "FROM_ENV"
    assert s.site_id == 7


def test_reads_solaredge_aliases(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SOLAREDGE_API_KEY", "ALIAS_KEY")
    monkeypatch.setenv("SOLAREDGE_SITE_ID", "9")
    s = Settings()
    assert s.api_key == "ALIAS_KEY"
    assert s.site_id == 9


def test_missing_config_raises_config_error(monkeypatch, tmp_path):
    import pytest
    from solaredge_mcp.config import get_settings
    from solaredge_mcp.errors import ConfigError

    monkeypatch.chdir(tmp_path)  # no .env here
    for var in ("api_key", "anlagen_id", "SOLAREDGE_API_KEY", "SOLAREDGE_SITE_ID"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(ConfigError):
        get_settings()
