# tests/test_tool_forecast.py
import datetime as dt

import httpx
import pytest
import respx

from solaredge_mcp.client import SolarEdgeClient
from solaredge_mcp.errors import ValidationError
from solaredge_mcp.oauth import OAuthClient
from solaredge_mcp.tools.forecast import forecast

from .conftest import BASE, TOKEN_URL, MemoryStore, make_settings

NOW = dt.datetime(2026, 11, 4, 10, 7, 0, tzinfo=dt.timezone.utc)


def day(d, v):
    return {"timestamp": f"2026-11-{d:02d}T00:00:00+01:00", "value": v}


def make_client():
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json={
        "access_token": "A", "refresh_token": "R", "expires_in": 7200}))
    settings = make_settings()
    return SolarEdgeClient(settings, oauth=OAuthClient(settings, MemoryStore()))


@respx.mock
def test_average_of_complete_days_only():
    route = respx.get(f"{BASE}/sites/1/energy").mock(return_value=httpx.Response(200, json={
        "unit": "WH", "resolution": "DAY",
        # Nov 1 is partial (window starts Nov 1 10:00Z), Nov 4 is today.
        "values": [day(1, 100.0), day(2, 8000.0), day(3, 6000.0), day(4, 500.0)],
    }))
    data, calls = forecast(make_client(), 1, "weekly", lookback_days=3, now=NOW)
    params = route.calls[0].request.url.params
    assert params["resolution"] == "DAY"
    assert params["from"] == "2026-11-01T10:00:00Z" and params["to"] == "2026-11-04T10:00:00Z"
    assert data["days_with_data"] == 2
    assert data["avg_daily_production_wh"] == 7000.0
    assert data["estimated_production_wh"] == 49000.0
    assert calls == 1


@respx.mock
def test_long_lookback_is_chunked():
    route = respx.get(f"{BASE}/sites/1/energy").mock(
        return_value=httpx.Response(200, json={"unit": "WH", "values": []}))
    data, calls = forecast(make_client(), 1, "daily", lookback_days=60, now=NOW)
    assert calls == 3 == route.call_count
    assert data["avg_daily_production_wh"] is None


@pytest.mark.parametrize("ftype,days", [("monthly", 14), ("daily", 0), ("daily", 400)])
def test_invalid_args(ftype, days):
    with pytest.raises(ValidationError):
        forecast(object(), 1, ftype, days, now=NOW)
