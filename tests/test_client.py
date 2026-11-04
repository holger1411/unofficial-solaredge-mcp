# tests/test_client.py
import json
import logging

import httpx
import pytest
import respx

from solaredge_mcp.client import SolarEdgeClient
from solaredge_mcp.errors import (
    AuthError, CreditLimitError, DailyLimitExceeded, RateLimitError, ServerError, ValidationError,
)
from solaredge_mcp.oauth import OAuthClient

from .conftest import BASE, CLIENT_SECRET, REFRESH_TOKEN, TOKEN_URL, MemoryStore, make_settings

SECRETS = (CLIENT_SECRET, REFRESH_TOKEN, "ACCESS-1", "ACCESS-2", "REFRESH-1", "REFRESH-2")


def token_route():
    return respx.post(TOKEN_URL).mock(side_effect=[
        httpx.Response(200, json={"access_token": f"ACCESS-{i}", "refresh_token": f"REFRESH-{i}",
                                  "expires_in": 7200, "token_type": "Bearer"})
        for i in (1, 2, 3)
    ])


def make_client(limit=60, store=None):
    settings = make_settings(daily_request_limit=limit)
    store = store or MemoryStore()
    return SolarEdgeClient(settings, oauth=OAuthClient(settings, store)), store


@respx.mock
def test_bearer_header_and_no_token_in_url():
    token_route()
    route = respx.get(f"{BASE}/sites/1/overview").mock(return_value=httpx.Response(200, json={"siteId": 1}))
    client, store = make_client()
    assert client.get_overview(1) == {"siteId": 1}
    request = route.calls[0].request
    assert request.headers["authorization"] == "Bearer ACCESS-1"
    assert request.headers["accept"] == "application/json"
    for secret in SECRETS:
        assert secret not in str(request.url)
    assert store.saved == ["REFRESH-1"]


@respx.mock
def test_iso_z_window_and_repeated_types_params():
    token_route()
    power = respx.get(f"{BASE}/sites/1/power").mock(return_value=httpx.Response(200, json={"values": []}))
    devices = respx.get(f"{BASE}/sites/1/devices").mock(return_value=httpx.Response(200, json=[]))
    client, _ = make_client()
    client.get_power(1, "2026-11-04T08:00:00Z", "2026-11-04T09:00:00Z")
    client.get_devices(1)
    params = power.calls[0].request.url.params
    assert params["from"] == "2026-11-04T08:00:00Z" and params["to"] == "2026-11-04T09:00:00Z"
    assert params["resolution"] == "QUARTER_HOUR" and params["unit"] == "W"
    assert devices.calls[0].request.url.params.get_list("types") == ["INVERTER", "METER", "BATTERY"]


@respx.mock
def test_cache_hit_costs_no_call_and_cache_key_has_no_token():
    token_route()
    route = respx.get(f"{BASE}/sites/1/overview").mock(return_value=httpx.Response(200, json={}))
    client, _ = make_client()
    client.get_overview(1)
    client.get_overview(1)
    assert route.call_count == 1 and client.network_calls == 1
    for key in client._cache._data:
        for secret in SECRETS:
            assert secret not in key


@respx.mock
def test_401_forces_one_refresh_and_retries():
    tokens = token_route()
    route = respx.get(f"{BASE}/sites/1").mock(side_effect=[
        httpx.Response(401, json={"detail": "expired"}), httpx.Response(200, json={"siteId": 1}),
    ])
    client, store = make_client()
    assert client.get_site(1) == {"siteId": 1}
    assert tokens.call_count == 2
    assert route.calls[1].request.headers["authorization"] == "Bearer ACCESS-2"
    assert store.saved == ["REFRESH-1", "REFRESH-2"]


@respx.mock
def test_persistent_401_raises_auth_error():
    token_route()
    respx.get(f"{BASE}/sites/1").mock(return_value=httpx.Response(401, json={"detail": "nope"}))
    client, _ = make_client()
    with pytest.raises(AuthError) as excinfo:
        client.get_site(1)
    assert "solaredge-mcp auth" in str(excinfo.value)


@respx.mock
def test_400_problem_detail_maps_to_validation_error():
    token_route()
    respx.get(f"{BASE}/sites/1/power").mock(return_value=httpx.Response(
        400, json={"detail": "Failed to convert '2026-11-04T08:00:00' to required type [Instant]"}))
    client, _ = make_client()
    with pytest.raises(ValidationError, match="Instant"):
        client.get_power(1, "a", "b")


@respx.mock
def test_429_rate_vs_credit_limit():
    token_route()
    respx.get(f"{BASE}/sites/1").mock(return_value=httpx.Response(
        429, headers={"x-ratelimit-remaining-minute": "0", "retry-after": "30"}))
    respx.get(f"{BASE}/sites/2").mock(return_value=httpx.Response(
        429, headers={"x-ratelimit-remaining-minute": "5"}))
    client, _ = make_client()
    with pytest.raises(RateLimitError):
        client.get_site(1)
    with pytest.raises(CreditLimitError):
        client.get_site(2)


@respx.mock
def test_daily_budget_blocks_before_calling_api():
    token_route()
    route = respx.get(url__regex=rf"{BASE}/sites/\d+$").mock(return_value=httpx.Response(200, json={}))
    client, _ = make_client(limit=2)
    client.get_site(1)
    client.get_site(2)
    with pytest.raises(DailyLimitExceeded):
        client.get_site(3)
    assert route.call_count == 2


@respx.mock
def test_ratelimit_header_recorded():
    token_route()
    respx.get(f"{BASE}/sites/1").mock(return_value=httpx.Response(
        200, json={}, headers={"x-ratelimit-remaining-minute": "7"}))
    client, _ = make_client()
    client.get_site(1)
    assert client.ratelimit_remaining_minute == "7"


@respx.mock
def test_transport_error_hides_details():
    token_route()
    respx.get(f"{BASE}/sites/1").mock(side_effect=httpx.ConnectError("boom ACCESS-1"))
    client, _ = make_client()
    with pytest.raises(ServerError) as excinfo:
        client.get_site(1)
    assert "ACCESS-1" not in str(excinfo.value)


@respx.mock
def test_no_secrets_in_logs(caplog):
    caplog.set_level(logging.DEBUG)
    token_route()
    respx.get(f"{BASE}/sites/1").mock(return_value=httpx.Response(200, json={}))
    client, _ = make_client()
    client.get_site(1)
    for secret in SECRETS:
        assert secret not in caplog.text


@respx.mock
def test_derived_cache_helper():
    client, _ = make_client()
    calls = []
    assert client.cached("k", 60, lambda: calls.append(1) or 42) == 42
    assert client.cached("k", 60, lambda: calls.append(1) or 43) == 42
    assert calls == [1]
