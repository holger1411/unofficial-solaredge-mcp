# tests/test_server.py
"""The server module must import cleanly and expose the four tools without
requiring a configured .env (client is built lazily)."""

import solaredge_mcp.server as server


def test_get_client_is_lazy_singleton(monkeypatch):
    built = {"count": 0}

    class FakeClient:
        def __init__(self, settings):
            built["count"] += 1

    monkeypatch.setattr(server, "SolarEdgeClient", FakeClient)
    monkeypatch.setattr(server, "get_settings", lambda: object())
    server._client = None  # reset singleton

    c1 = server.get_client()
    c2 = server.get_client()
    assert c1 is c2
    assert built["count"] == 1


def test_four_tools_registered():
    # FastMCP stores registered tools; ensure our four names are present.
    names = {t.name for t in server.mcp._tool_manager.list_tools()}
    assert {
        "solaredge_live_status",
        "solaredge_energy_analysis",
        "solaredge_diagnosis",
        "solaredge_forecast",
    } <= names
