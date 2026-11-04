# tests/test_oauth.py
import json
import logging
import threading
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx

from solaredge_mcp.errors import AuthError
from solaredge_mcp.oauth import OAuthClient

from .conftest import CLIENT_SECRET, REFRESH_TOKEN, TOKEN_URL, MemoryStore, make_settings


def token_response(access="ACCESS-1", refresh="REFRESH-1", expires_in=7200):
    return httpx.Response(
        200,
        json={
            "access_token": access,
            "refresh_token": refresh,
            "expires_in": expires_in,
            "token_type": "Bearer",
        },
    )


def make_oauth(store=None, clock=None):
    clock = clock if clock is not None else {"t": 1000.0}
    return OAuthClient(make_settings(), store or MemoryStore(), time_fn=lambda: clock["t"])


def test_authorize_url_contains_required_params():
    url = make_oauth().authorize_url("STATE123")
    parsed = urlparse(url)
    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == "https://connect.solaredge.com/authorize"
    q = parse_qs(parsed.query)
    assert q["client_id"] == ["CLIENT-ID"]
    assert q["redirect_uri"] == ["http://localhost"]
    assert q["response_type"] == ["code"]
    assert q["scope"] == ["SITE_DATA DEVICE_DATA"]
    assert q["access_duration"] == ["24"]
    assert q["state"] == ["STATE123"]
    assert CLIENT_SECRET not in url


@respx.mock
def test_refresh_sends_json_body_and_persists_rotated_token():
    route = respx.post(TOKEN_URL).mock(return_value=token_response())
    store = MemoryStore()
    oauth = make_oauth(store)
    assert oauth.get_access_token() == "ACCESS-1"
    body = json.loads(route.calls[0].request.content)
    assert route.calls[0].request.headers["content-type"] == "application/json"
    assert body == {
        "grant_type": "refresh_token",
        "refresh_token": REFRESH_TOKEN,
        "client_id": "CLIENT-ID",
        "client_secret": CLIENT_SECRET,
    }
    assert store.saved == ["REFRESH-1"]


@respx.mock
def test_access_token_cached_until_60s_before_expiry():
    route = respx.post(TOKEN_URL).mock(
        side_effect=[token_response("A1", "R1"), token_response("A2", "R2")]
    )
    clock = {"t": 1000.0}
    store = MemoryStore()
    oauth = make_oauth(store, clock)
    assert oauth.get_access_token() == "A1"
    clock["t"] += 7200 - 61
    assert oauth.get_access_token() == "A1"
    assert route.call_count == 1
    clock["t"] += 2  # now inside the 60 s margin
    assert oauth.get_access_token() == "A2"
    assert route.call_count == 2
    assert store.saved == ["R1", "R2"]
    # The second refresh used the rotated token, re-read from the store.
    assert json.loads(route.calls[1].request.content)["refresh_token"] == "R1"


@respx.mock
def test_refresh_rereads_store_before_refreshing():
    route = respx.post(TOKEN_URL).mock(
        side_effect=[token_response("A1", "R1"), token_response("A2", "R2")]
    )
    store = MemoryStore()
    oauth = make_oauth(store)
    oauth.get_access_token()
    store.token = "ROTATED-BY-OTHER-PROCESS"
    oauth.get_access_token(force_refresh=True)
    assert json.loads(route.calls[1].request.content)["refresh_token"] == "ROTATED-BY-OTHER-PROCESS"


@respx.mock
def test_invalid_grant_rereads_store_and_retries_when_token_changed():
    calls = {"n": 0}
    store = MemoryStore("STALE")

    def responder(request):
        calls["n"] += 1
        sent = json.loads(request.content)["refresh_token"]
        if sent == "STALE":
            # Simulate a concurrent process that rotated the token meanwhile.
            store.token = "FRESH"
            return httpx.Response(400, json={"error": "invalid_grant", "error_description": "bad"})
        return token_response("A-OK", "R-NEXT")

    respx.post(TOKEN_URL).mock(side_effect=responder)
    oauth = make_oauth(store)
    assert oauth.get_access_token() == "A-OK"
    assert calls["n"] == 2
    assert store.saved == ["R-NEXT"]


@respx.mock
def test_invalid_grant_with_unchanged_token_raises_auth_error_with_hint():
    respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(400, json={"error": "invalid_grant"})
    )
    store = MemoryStore()
    with pytest.raises(AuthError) as excinfo:
        make_oauth(store).get_access_token()
    assert "solaredge-mcp auth" in str(excinfo.value)
    assert REFRESH_TOKEN not in str(excinfo.value)
    assert REFRESH_TOKEN not in json.dumps(excinfo.value.details)
    assert store.saved == []


def test_missing_refresh_token_raises_auth_error():
    with pytest.raises(AuthError, match="solaredge-mcp auth"):
        make_oauth(MemoryStore(None)).get_access_token()


@respx.mock
def test_other_token_errors_do_not_leak_secrets():
    respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(400, json={"error": "invalid_client"})
    )
    with pytest.raises(AuthError) as excinfo:
        make_oauth().get_access_token()
    text = str(excinfo.value) + json.dumps(excinfo.value.details)
    assert "invalid_client" in text
    for secret in (CLIENT_SECRET, REFRESH_TOKEN):
        assert secret not in text


@respx.mock
def test_exchange_code_persists_refresh_token_and_returns_no_secrets():
    route = respx.post(TOKEN_URL).mock(return_value=token_response("A1", "R-NEW"))
    store = MemoryStore(None)
    oauth = make_oauth(store)
    meta = oauth.exchange_code("AUTH-CODE")
    body = json.loads(route.calls[0].request.content)
    assert body == {
        "grant_type": "authorization_code",
        "code": "AUTH-CODE",
        "redirect_uri": "http://localhost",
        "client_id": "CLIENT-ID",
        "client_secret": CLIENT_SECRET,
    }
    assert store.saved == ["R-NEW"]
    assert "R-NEW" not in json.dumps(meta) and "A1" not in json.dumps(meta)
    assert oauth.get_access_token() == "A1"  # cached, no second request
    assert route.call_count == 1


@respx.mock
def test_persist_failure_surfaces_auth_error():
    respx.post(TOKEN_URL).mock(return_value=token_response())

    class BrokenStore(MemoryStore):
        def save(self, refresh_token):
            raise OSError("disk full")

    with pytest.raises(AuthError, match="persist"):
        make_oauth(BrokenStore()).get_access_token()


@respx.mock
def test_concurrent_callers_trigger_single_refresh():
    route = respx.post(TOKEN_URL).mock(return_value=token_response())
    oauth = make_oauth()
    results = []
    threads = [threading.Thread(target=lambda: results.append(oauth.get_access_token())) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results == ["ACCESS-1"] * 8
    assert route.call_count == 1


@respx.mock
def test_no_secrets_in_logs(caplog):
    caplog.set_level(logging.DEBUG)
    respx.post(TOKEN_URL).mock(return_value=token_response("ACCESS-XYZ", "REFRESH-XYZ"))
    make_oauth().get_access_token()
    for secret in ("ACCESS-XYZ", "REFRESH-XYZ", CLIENT_SECRET, REFRESH_TOKEN):
        assert secret not in caplog.text
