# tests/test_auth.py
import io
import socket
import threading
import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx

from solaredge_mcp.auth import listener_address, run_auth
from solaredge_mcp.errors import ConfigError
from solaredge_mcp.oauth import OAuthClient

from .conftest import CLIENT_SECRET, TOKEN_URL, MemoryStore, make_settings


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_listener_address_defaults():
    assert listener_address("http://localhost") == ("localhost", 80, "/")
    assert listener_address("http://127.0.0.1:8765/callback") == ("127.0.0.1", 8765, "/callback")
    with pytest.raises(ConfigError):
        listener_address("https://example.com/cb")


def _run(settings, store, callback_query):
    """Run the auth flow; the fake browser hits the callback with a given query."""
    out = io.StringIO()
    oauth = OAuthClient(settings, store)
    result = {}

    def browser(url):
        q = parse_qs(urlparse(url).query)
        state = q["state"][0]
        query = callback_query(state)

        def hit():
            port = urlparse(settings.redirect_uri).port
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/cb?{query}", timeout=5).read()
            except urllib.error.HTTPError as exc:
                result.setdefault("statuses", []).append(exc.code)

        threading.Thread(target=hit, daemon=True).start()
        return True

    code = run_auth(settings, oauth=oauth, out=out, browser_open=browser, timeout=5)
    return code, out.getvalue(), result


@respx.mock
def test_successful_flow_stores_token_and_prints_site_id_without_secrets():
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json={
        "access_token": "ACCESS-AUTH", "refresh_token": "REFRESH-AUTH", "expires_in": 7200}))
    settings = make_settings(redirect_uri=f"http://127.0.0.1:{free_port()}/cb", site_id=None)
    store = MemoryStore(None)
    code, out, _ = _run(settings, store, lambda state: f"code=AUTH-CODE-XYZ&site_id=4265917&state={state}")
    assert code == 0
    assert store.saved == ["REFRESH-AUTH"]
    assert "4265917" in out and "SOLAREDGE_SITE_ID=4265917" in out
    for secret in ("ACCESS-AUTH", "REFRESH-AUTH", "AUTH-CODE-XYZ", CLIENT_SECRET):
        assert secret not in out


@respx.mock
def test_wrong_state_is_ignored_and_times_out():
    token = respx.post(TOKEN_URL)
    settings = make_settings(redirect_uri=f"http://127.0.0.1:{free_port()}/cb")
    store = MemoryStore(None)
    out = io.StringIO()

    def browser(url):
        port = urlparse(settings.redirect_uri).port

        def hit():
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/cb?code=EVIL&state=forged", timeout=5)
            except urllib.error.HTTPError:
                pass

        threading.Thread(target=hit, daemon=True).start()
        return True

    code = run_auth(settings, oauth=OAuthClient(settings, store), out=out, browser_open=browser, timeout=1.5)
    assert code == 1
    assert token.call_count == 0 and store.saved == []


@respx.mock
def test_consent_denied():
    settings = make_settings(redirect_uri=f"http://127.0.0.1:{free_port()}/cb")
    code, out, _ = _run(settings, MemoryStore(None), lambda state: f"error=access_denied&state={state}")
    assert code == 1 and "access_denied" in out


def test_no_browser_prints_url(monkeypatch):
    settings = make_settings(redirect_uri=f"http://127.0.0.1:{free_port()}/cb")
    out = io.StringIO()
    code = run_auth(settings, open_browser=False, oauth=OAuthClient(settings, MemoryStore(None)),
                    out=out, timeout=0.2)
    assert code == 1
    assert "https://connect.solaredge.com/authorize?" in out.getvalue()
    assert CLIENT_SECRET not in out.getvalue()
