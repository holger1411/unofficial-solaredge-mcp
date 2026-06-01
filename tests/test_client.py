# tests/test_client.py
import httpx
import pytest
import respx

from solaredge_mcp.config import Settings
from solaredge_mcp.client import SolarEdgeClient
from solaredge_mcp.errors import RateLimitError, AuthError, DailyLimitExceeded, ServerError

BASE = "https://api.test"


def make_client(limit: int = 300) -> SolarEdgeClient:
    settings = Settings(
        api_key="KEY", site_id=1, base_url=BASE,
        daily_request_limit=limit, request_timeout=5,
    )
    return SolarEdgeClient(settings)


@respx.mock
def test_get_overview_returns_json_and_injects_api_key():
    route = respx.get(f"{BASE}/site/1/overview").mock(
        return_value=httpx.Response(200, json={"overview": {"currentPower": {"power": 42}}})
    )
    client = make_client()
    result = client.get_overview(1)
    assert result["overview"]["currentPower"]["power"] == 42
    assert route.calls[0].request.url.params["api_key"] == "KEY"


@respx.mock
def test_second_identical_call_is_served_from_cache():
    route = respx.get(f"{BASE}/site/1/overview").mock(
        return_value=httpx.Response(200, json={"overview": {}})
    )
    client = make_client()
    client.get_overview(1)
    client.get_overview(1)
    assert route.call_count == 1
    assert client.network_calls == 1


@respx.mock
def test_429_maps_to_rate_limit_error():
    respx.get(f"{BASE}/site/1/overview").mock(return_value=httpx.Response(429, text="slow down"))
    client = make_client()
    with pytest.raises(RateLimitError):
        client.get_overview(1)


@respx.mock
def test_401_maps_to_auth_error():
    respx.get(f"{BASE}/site/1/details").mock(return_value=httpx.Response(401, text="nope"))
    client = make_client()
    with pytest.raises(AuthError):
        client.get_details(1)


@respx.mock
def test_daily_limit_blocks_before_request():
    respx.get(f"{BASE}/site/1/overview").mock(return_value=httpx.Response(200, json={"overview": {}}))
    respx.get(f"{BASE}/site/1/inventory").mock(return_value=httpx.Response(200, json={"Inventory": {}}))
    respx.get(f"{BASE}/site/1/details").mock(return_value=httpx.Response(200, json={"details": {}}))
    client = make_client(limit=2)
    client.get_overview(1)
    client.get_inventory(1)
    with pytest.raises(DailyLimitExceeded):
        client.get_details(1)


@respx.mock
def test_503_maps_to_server_error():
    respx.get(f"{BASE}/site/1/overview").mock(return_value=httpx.Response(503, text="down"))
    client = make_client()
    with pytest.raises(ServerError):
        client.get_overview(1)


@respx.mock
def test_timeout_maps_to_server_error():
    respx.get(f"{BASE}/site/1/overview").mock(side_effect=httpx.TimeoutException("timed out"))
    client = make_client()
    with pytest.raises(ServerError):
        client.get_overview(1)
