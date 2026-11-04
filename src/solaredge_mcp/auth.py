# src/solaredge_mcp/auth.py
"""``solaredge-mcp auth``: one-time OAuth consent (SolarEdge "Site Access").

Starts a short-lived HTTP listener on SOLAREDGE_REDIRECT_URI, opens the
SolarEdge consent page, validates ``state``, exchanges the authorization code
and stores the refresh token. Tokens and the code are never printed or logged.
"""

from __future__ import annotations

import secrets
import socket
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Callable, TextIO
from urllib.parse import parse_qs, urlparse

from .config import Settings
from .errors import ConfigError, SolarEdgeError
from .oauth import OAuthClient
from .token_store import build_token_store

AUTH_TIMEOUT_SECONDS = 600

_SUCCESS_PAGE = (
    "<!doctype html><meta charset='utf-8'><title>SolarEdge MCP</title>"
    "<h1>Access granted</h1><p>You can close this window and return to the terminal.</p>"
)
_ERROR_PAGE = (
    "<!doctype html><meta charset='utf-8'><title>SolarEdge MCP</title>"
    "<h1>Authorization failed</h1><p>See the terminal for details.</p>"
)


class CallbackResult:
    def __init__(self) -> None:
        self.event = threading.Event()
        self.code: str | None = None
        self.site_id: str | None = None
        self.external_id: str | None = None
        self.error: str | None = None


def listener_address(redirect_uri: str) -> tuple[str, int, str]:
    """(host, port, path) to listen on for a redirect URI like ``http://localhost``."""
    parsed = urlparse(redirect_uri)
    if parsed.scheme != "http":
        raise ConfigError(
            "SOLAREDGE_REDIRECT_URI must be a local http:// URL for `solaredge-mcp auth` "
            f"(got scheme {parsed.scheme!r}).",
        )
    host = parsed.hostname or "localhost"
    port = parsed.port or 80
    path = parsed.path or "/"
    return host, port, path


def _make_handler(path: str, state: str, result: CallbackResult) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server API
            parsed = urlparse(self.path)
            if parsed.path.rstrip("/") != path.rstrip("/"):
                self.send_error(404)
                return
            query = {k: v[0] for k, v in parse_qs(parsed.query).items() if v}
            if query.get("state") != state:
                # Not our flow (or a forged request): ignore and keep waiting.
                self._respond(400, _ERROR_PAGE)
                return
            if "error" in query:
                result.error = query.get("error_description") or query["error"]
                self._respond(400, _ERROR_PAGE)
            elif "code" in query:
                result.code = query["code"]
                result.site_id = query.get("site_id")
                result.external_id = query.get("external_id")
                self._respond(200, _SUCCESS_PAGE)
            else:
                self._respond(400, _ERROR_PAGE)
                return
            result.event.set()

        def _respond(self, status: int, body: str) -> None:
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            # The request line contains the authorization code: never log it.
            return

    return Handler


class _IPv6Server(HTTPServer):
    address_family = socket.AF_INET6


def _bind_servers(host: str, port: int, handler: type[BaseHTTPRequestHandler]) -> list[HTTPServer]:
    """Bind loopback listeners (IPv4 and, for ``localhost``, IPv6 too)."""
    servers: list[HTTPServer] = []
    errors: list[OSError] = []
    targets = [("127.0.0.1", HTTPServer), ("::1", _IPv6Server)] if host == "localhost" else [(host, HTTPServer)]
    for address, cls in targets:
        try:
            servers.append(cls((address, port), handler))
        except OSError as exc:
            errors.append(exc)
    if not servers:
        hint = (
            " Ports below 1024 may need privileges on Linux: register a redirect URI "
            "with a high port (e.g. http://localhost:8765) and set SOLAREDGE_REDIRECT_URI."
            if port < 1024 else ""
        )
        raise ConfigError(
            f"Could not listen on {host}:{port} ({type(errors[0]).__name__}: "
            f"{errors[0].strerror or errors[0]}).{hint}"
        )
    return servers


def run_auth(
    settings: Settings,
    open_browser: bool = True,
    timeout: float = AUTH_TIMEOUT_SECONDS,
    out: TextIO = sys.stdout,
    oauth: OAuthClient | None = None,
    browser_open: Callable[[str], Any] = webbrowser.open,
) -> int:
    """Run the consent flow. Returns a process exit code."""
    settings.require_oauth()
    oauth = oauth or OAuthClient(settings, build_token_store(settings))
    host, port, path = listener_address(settings.redirect_uri)
    state = secrets.token_urlsafe(24)
    result = CallbackResult()
    servers = _bind_servers(host, port, _make_handler(path, state, result))
    threads = [threading.Thread(target=s.serve_forever, daemon=True) for s in servers]
    for t in threads:
        t.start()
    try:
        url = oauth.authorize_url(state)
        print(f"Waiting for the SolarEdge consent callback on {settings.redirect_uri} "
              f"(timeout {int(timeout // 60)} min).", file=out)
        if open_browser:
            print("Opening the SolarEdge consent page in your browser…", file=out)
            if not browser_open(url):
                print(f"Could not open a browser. Open this URL manually:\n{url}", file=out)
        else:
            print(f"Open this URL in a browser:\n{url}", file=out)

        if not result.event.wait(timeout):
            print("Timed out waiting for the consent callback. Nothing was stored.", file=out)
            return 1
    finally:
        for s in servers:
            s.shutdown()
            s.server_close()

    if result.error or not result.code:
        print(f"Authorization was not granted: {result.error or 'no code received'}.", file=out)
        return 1
    try:
        oauth.exchange_code(result.code)
    except SolarEdgeError as exc:
        print(f"Token exchange failed: {exc}", file=out)
        return 1

    print(f"Access granted. Refresh token stored in {oauth.store.describe()}.", file=out)
    if result.site_id:
        print(f"Granted site ID: {result.site_id}", file=out)
        if settings.site_id is None:
            print(f"Set SOLAREDGE_SITE_ID={result.site_id} in your environment / MCP client config.",
                  file=out)
        elif str(settings.site_id) != str(result.site_id):
            print(f"Note: SOLAREDGE_SITE_ID is {settings.site_id}, but access was granted for "
                  f"site {result.site_id}. Update SOLAREDGE_SITE_ID.", file=out)
    return 0
