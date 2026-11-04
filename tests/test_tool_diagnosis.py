# tests/test_tool_diagnosis.py
import datetime as dt

import httpx
import pytest
import respx

from solaredge_mcp.client import SolarEdgeClient
from solaredge_mcp.errors import ValidationError
from solaredge_mcp.oauth import OAuthClient
from solaredge_mcp.tools.diagnosis import diagnosis

from . import fixtures as fx
from .conftest import BASE, TOKEN_URL, MemoryStore, make_settings

NOW = dt.datetime(2026, 11, 4, 10, 7, 0, tzinfo=dt.timezone.utc)


def setup(site=fx.SITE, inverter_tel=fx.INVERTER_TELEMETRY):
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json={
        "access_token": "A", "refresh_token": "R", "expires_in": 7200}))
    respx.get(f"{BASE}/sites/1").mock(return_value=httpx.Response(200, json=site))
    respx.get(f"{BASE}/sites/1/devices").mock(return_value=httpx.Response(200, json=fx.DEVICES))
    inv = respx.get(f"{BASE}/sites/1/inverters/telemetry").mock(return_value=httpx.Response(200, json=inverter_tel))
    respx.get(f"{BASE}/sites/1/storage/telemetry").mock(return_value=httpx.Response(200, json=fx.STORAGE_HOURLY))
    respx.get(f"{BASE}/sites/1/overview").mock(return_value=httpx.Response(200, json=fx.OVERVIEW))
    settings = make_settings()
    return SolarEdgeClient(settings, oauth=OAuthClient(settings, MemoryStore())), inv


@respx.mock
def test_comprehensive():
    client, inv = setup()
    data, calls = diagnosis(client, 1, "comprehensive", now=NOW)
    assert calls == 5
    params = inv.calls[0].request.url.params
    assert params["resolution"] == "HOUR"
    assert (params["from"], params["to"]) == ("2026-11-03T10:00:00Z", "2026-11-04T10:00:00Z")
    inverter = data["inverters"][0]
    assert inverter["firmware_version"] == "4.21.30"
    assert inverter["latest_power_w"] == 3600.0
    assert {m["meter_type"] for m in data["meters"]} == {"FeedIn", "Consumption"}
    battery = data["batteries"][0]
    assert battery["state_of_energy_pct"] == 36.7
    assert battery["soh"] is None
    assert battery["estimated_usable_capacity_wh"] == pytest.approx(8755, abs=1)
    assert any("State of Health" in n for n in data["notes"])
    assert data["data_freshness"]["is_fresh"] is True
    assert data["performance_today"]["specific_yield_kwh_per_kwp"] == pytest.approx(0.646, abs=1e-3)
    assert data["recommendations"] == ["No issues detected."]


@respx.mock
def test_health_is_cheaper_and_flags_stale_data():
    stale_site = {**fx.SITE, "lastUpdateTime": "2026-11-01T10:00:00+01:00"}
    client, _ = setup(site=stale_site, inverter_tel={"inverters": {}})
    data, calls = diagnosis(client, 1, "health", now=NOW)
    assert calls == 3
    assert data["batteries"] is None
    assert data["data_freshness"]["is_fresh"] is False
    assert any("stale" in r for r in data["recommendations"])


def test_invalid_check_type():
    with pytest.raises(ValidationError):
        diagnosis(object(), 1, "bogus", now=NOW)
