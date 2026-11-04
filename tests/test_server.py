# tests/test_server.py
"""The server module must import cleanly and expose the four tools without
requiring configuration (client is built lazily)."""

import pytest

import solaredge_mcp.server as server


def test_get_client_is_lazy_singleton(monkeypatch):
    built = {"count": 0}

    class FakeClient:
        def __init__(self, settings):
            built["count"] += 1

    monkeypatch.setattr(server, "SolarEdgeClient", FakeClient)
    monkeypatch.setattr(server, "get_settings", lambda: object())
    server._client = None
    try:
        c1 = server.get_client()
        c2 = server.get_client()
        assert c1 is c2
        assert built["count"] == 1
    finally:
        server._client = None


def test_four_tools_registered():
    names = {t.name for t in server.mcp._tool_manager.list_tools()}
    assert {
        "solaredge_live_status",
        "solaredge_energy_analysis",
        "solaredge_diagnosis",
        "solaredge_forecast",
    } <= names


def test_missing_config_returns_error_envelope():
    server._client = None
    env = server.solaredge_live_status()
    assert env["error"]["code"] == "CONFIG_ERROR"


def test_v1_only_config_reports_retirement(monkeypatch):
    monkeypatch.setenv("SOLAREDGE_API_KEY", "OLD-KEY")
    server._client = None
    env = server.solaredge_live_status()
    assert env["error"]["code"] == "CONFIG_ERROR"
    assert "retired" in env["error"]["message"]
    assert "OLD-KEY" not in str(env)


def test_cli_auth_subcommand_dispatches(monkeypatch):
    import solaredge_mcp.auth as auth

    monkeypatch.setenv("SOLAREDGE_CLIENT_ID", "cid")
    monkeypatch.setenv("SOLAREDGE_CLIENT_SECRET", "sec")
    seen = {}

    def fake_run_auth(settings, open_browser=True):
        seen["open_browser"] = open_browser
        return 0

    monkeypatch.setattr(auth, "run_auth", fake_run_auth)
    with pytest.raises(SystemExit) as excinfo:
        server.main(["auth", "--no-browser"])
    assert excinfo.value.code == 0
    assert seen == {"open_browser": False}


def test_cli_auth_without_config_fails_cleanly(capsys):
    with pytest.raises(SystemExit) as excinfo:
        server.main(["auth"])
    assert excinfo.value.code == 1
    assert "SOLAREDGE_CLIENT_ID" in capsys.readouterr().err
