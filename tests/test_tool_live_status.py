# tests/test_tool_live_status.py
import datetime as dt
import json

import httpx
import pytest
import respx

from solaredge_mcp.client import SolarEdgeClient
from solaredge_mcp.oauth import OAuthClient
from solaredge_mcp.tools.live_status import NOTE, live_status

from . import fixtures as fx
from .conftest import BASE, CLIENT_SECRET, REFRESH_TOKEN, TOKEN_URL, MemoryStore, make_settings

NOW = dt.datetime(2026, 11, 4, 10, 7, 0, tzinfo=dt.timezone.utc)

CONTRACT_KEYS = {
    "data_resolution", "note", "timestamp", "current_power_w", "power_flow", "battery",
    "energy_today_wh", "pv_generation_today_wh", "consumption_today_wh",
    "self_consumption_today_wh", "feed_in_today_wh", "grid_import_today_wh",
    "battery_charged_today_wh", "battery_discharged_today_wh", "energy_lifetime_wh",
}
FLOW_KEYS = {"pv_w", "load_w", "grid_import_w", "grid_export_w", "battery_charge_w", "battery_discharge_w"}


def setup_routes(meters=fx.METERS_GRID_ONLY, storage=fx.STORAGE):
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json={
        "access_token": "ACCESS-LS", "refresh_token": "REFRESH-LS", "expires_in": 7200}))
    routes = {
        "overview": respx.get(f"{BASE}/sites/1/overview").mock(return_value=httpx.Response(200, json=fx.OVERVIEW)),
        "power": respx.get(f"{BASE}/sites/1/power").mock(return_value=httpx.Response(200, json=fx.POWER)),
        "meters": respx.get(f"{BASE}/sites/1/meters/telemetry").mock(
            return_value=httpx.Response(200, json=meters) if isinstance(meters, dict) else meters),
        "storage": respx.get(f"{BASE}/sites/1/storage/telemetry").mock(
            return_value=httpx.Response(200, json=storage) if isinstance(storage, dict) else storage),
        "site": respx.get(f"{BASE}/sites/1").mock(return_value=httpx.Response(200, json=fx.SITE)),
        "energy": respx.get(f"{BASE}/sites/1/energy").mock(return_value=httpx.Response(200, json=fx.ENERGY_YEARS)),
    }
    return routes


def make_client():
    settings = make_settings()
    return SolarEdgeClient(settings, oauth=OAuthClient(settings, MemoryStore()))


@respx.mock
def test_contract_with_derived_load():
    routes = setup_routes()
    data, calls = live_status(make_client(), 1, now=NOW)

    assert set(data) == CONTRACT_KEYS
    assert set(data["power_flow"]) == FLOW_KEYS
    assert data["data_resolution"] == "QUARTER_HOUR"
    assert data["note"] == NOTE
    assert data["timestamp"] == fx.T3  # latest non-null /power bucket
    assert data["current_power_w"] == data["power_flow"]["pv_w"] == 3723.6
    flow = data["power_flow"]
    assert flow["grid_import_w"] == 7.7
    assert flow["grid_export_w"] == 3.0
    assert flow["battery_charge_w"] == 1762.3
    assert flow["battery_discharge_w"] == 0.0
    expected_load = 3723.5825 + 7.687246 + 0.0 - 3.049815 - 1762.3334
    assert flow["load_w"] == pytest.approx(round(expected_load, 1))
    assert data["battery"] == {"charge_level_pct": 36.7, "status": "charging", "current_power_w": 1762.3}
    assert data["energy_today_wh"] == data["pv_generation_today_wh"] == 6398.1
    assert data["consumption_today_wh"] == 30526.5
    assert data["self_consumption_today_wh"] == 4515.4
    assert data["feed_in_today_wh"] == 45.9
    assert data["grid_import_today_wh"] == 18501.4
    assert data["battery_charged_today_wh"] == 1836.9
    assert data["battery_discharged_today_wh"] == 7509.8
    assert data["energy_lifetime_wh"] == 14000500.0  # KWH YEAR buckets -> Wh, nulls skipped

    # live calls use ISO-Z windows for the last hour aligned to 15 min
    params = routes["power"].calls[0].request.url.params
    assert (params["from"], params["to"]) == ("2026-11-04T09:00:00Z", "2026-11-04T10:00:00Z")
    energy_params = routes["energy"].calls[0].request.url.params
    assert energy_params["resolution"] == "YEAR"
    assert energy_params["from"] == "2021-03-31T22:00:00Z"
    assert energy_params["to"].endswith("Z")
    assert calls == 6  # 4 live + site + lifetime energy

    text = json.dumps(data)
    for secret in (CLIENT_SECRET, REFRESH_TOKEN, "ACCESS-LS", "REFRESH-LS"):
        assert secret not in text


@respx.mock
def test_second_call_is_free_and_lifetime_cached():
    setup_routes()
    client = make_client()
    live_status(client, 1, now=NOW)
    _, calls = live_status(client, 1, now=NOW + dt.timedelta(minutes=5))
    assert calls == 0
    # Next quarter hour: only the 3 windowed live calls are new (overview TTL 15 min still valid
    # within the same process tick here), lifetime/site stay cached.
    _, calls = live_status(client, 1, now=NOW + dt.timedelta(minutes=10))
    assert calls <= 4


@respx.mock
def test_cold_live_calls_cost_at_most_four_when_lifetime_cached():
    routes = setup_routes()
    client = make_client()
    client.cached("lifetime_energy:1", 3600, lambda: 1.0)
    _, calls = live_status(client, 1, now=NOW)
    assert calls == 4
    assert routes["site"].call_count == 0 and routes["energy"].call_count == 0


@respx.mock
def test_consumption_meter_used_when_present():
    setup_routes(meters=fx.METERS_WITH_CONSUMPTION)
    data, _ = live_status(make_client(), 1, now=NOW)
    assert data["power_flow"]["load_w"] == 2000.3


@respx.mock
def test_site_without_battery_or_meter():
    setup_routes(meters=httpx.Response(404, json={"detail": "no meters"}),
                 storage=httpx.Response(200, json={"storage": {}}))
    data, _ = live_status(make_client(), 1, now=NOW)
    assert data["battery"] is None
    flow = data["power_flow"]
    assert flow["grid_import_w"] is None and flow["battery_charge_w"] is None
    assert flow["load_w"] == 3723.6  # derived: pv only


@respx.mock
def test_derived_load_clamped_at_zero():
    big_charge = {"storage": {"B": {"chargePower": {"unit": "W", "values": [{"timestamp": fx.T3, "value": 9999.0}]}}}}
    setup_routes(storage=big_charge)
    data, _ = live_status(make_client(), 1, now=NOW)
    assert data["power_flow"]["load_w"] == 0.0
    assert data["battery"]["status"] == "charging"
    assert data["battery"]["charge_level_pct"] is None


@respx.mock
def test_discharging_status():
    discharging = {"storage": {"B": {
        "chargePower": {"unit": "W", "values": [{"timestamp": fx.T3, "value": 0.0}]},
        "dischargePower": {"unit": "W", "values": [{"timestamp": fx.T3, "value": 800.0}]},
    }}}
    setup_routes(storage=discharging)
    data, _ = live_status(make_client(), 1, now=NOW)
    assert data["battery"]["status"] == "discharging"
    assert data["battery"]["current_power_w"] == -800.0


@respx.mock
def test_lifetime_failure_yields_null_not_error():
    routes = setup_routes()
    routes["site"].mock(return_value=httpx.Response(500))
    data, _ = live_status(make_client(), 1, now=NOW)
    assert data["energy_lifetime_wh"] is None
    assert data["current_power_w"] == 3723.6
