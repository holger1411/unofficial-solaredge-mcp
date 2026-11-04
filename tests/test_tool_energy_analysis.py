# tests/test_tool_energy_analysis.py
import datetime as dt

import httpx
import pytest
import respx

from solaredge_mcp.client import SolarEdgeClient
from solaredge_mcp.errors import ValidationError
from solaredge_mcp.oauth import OAuthClient
from solaredge_mcp.tools.energy_analysis import energy_analysis

from . import fixtures as fx
from .conftest import BASE, TOKEN_URL, MemoryStore, make_settings

NOW = dt.datetime(2026, 11, 4, 10, 7, 0, tzinfo=dt.timezone.utc)


def make_client():
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json={
        "access_token": "A", "refresh_token": "R", "expires_in": 7200}))
    settings = make_settings()
    return SolarEdgeClient(settings, oauth=OAuthClient(settings, MemoryStore()))


@respx.mock
def test_week_uses_overview_with_iso_z_window():
    route = respx.get(f"{BASE}/sites/1/overview").mock(return_value=httpx.Response(200, json=fx.OVERVIEW))
    data, calls = energy_analysis(make_client(), 1, "1w", now=NOW)
    params = route.calls[0].request.url.params
    assert params["from"] == "2026-10-28T10:00:00Z"
    assert params["to"] == "2026-11-04T10:00:00Z"
    assert calls == 1
    s = data["summary"]
    assert s["pv_generation"] == pytest.approx(6398.1294)
    assert s["grid_import"] == pytest.approx(18501.39)
    assert 0 < s["self_sufficiency_rate"] < 1


@respx.mock
def test_today_uses_parameterless_overview():
    route = respx.get(f"{BASE}/sites/1/overview").mock(return_value=httpx.Response(200, json=fx.OVERVIEW))
    data, _ = energy_analysis(make_client(), 1, "today", now=NOW)
    assert not route.calls[0].request.url.params
    assert data["start"] is None


@respx.mock
def test_custom_naive_dates_in_site_timezone():
    respx.get(f"{BASE}/sites/1").mock(return_value=httpx.Response(200, json=fx.SITE))
    route = respx.get(f"{BASE}/sites/1/overview").mock(return_value=httpx.Response(200, json=fx.OVERVIEW))
    data, calls = energy_analysis(make_client(), 1, "custom", "2026-11-01", "2026-11-03", now=NOW)
    params = route.calls[0].request.url.params
    assert params["from"] == "2026-10-31T23:00:00Z"
    assert params["to"] == "2026-11-02T23:00:00Z"
    assert calls == 2


def test_invalid_range():
    with pytest.raises(ValidationError):
        energy_analysis(object(), 1, "bogus", now=NOW)
