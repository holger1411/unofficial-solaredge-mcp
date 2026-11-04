# src/solaredge_mcp/oauth.py
"""OAuth 2.0 "Site Access" for the SolarEdge Monitoring API V2.

- Authorization-code exchange (used by ``solaredge-mcp auth``).
- Thread-safe in-memory access-token cache, refreshed 60 s before expiry.
- Refresh-token rotation: SolarEdge returns a new refresh token on every refresh
  and invalidates the old one, so the store is re-read before each refresh and
  the new token is persisted immediately.

Tokens and the client secret never appear in logs, URLs or exception messages.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable
from urllib.parse import urlencode

import httpx

from .config import Settings
from .errors import AuthError, ServerError
from .token_store import TokenStore

logger = logging.getLogger(__name__)

SCOPES = "SITE_DATA DEVICE_DATA"
ACCESS_DURATION_MONTHS = 24
REFRESH_MARGIN_SECONDS = 60
RUN_AUTH_HINT = "Run `solaredge-mcp auth` to grant access again."


class InvalidGrant(AuthError):
    """The token endpoint answered ``invalid_grant`` (stale/revoked token or code)."""


class OAuthClient:
    def __init__(
        self,
        settings: Settings,
        store: TokenStore,
        http_client: httpx.Client | None = None,
        time_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        settings.require_oauth()
        self._settings = settings
        self._store = store
        self._http = http_client or httpx.Client(timeout=settings.request_timeout)
        self._time_fn = time_fn
        self._lock = threading.Lock()
        self._access_token: str | None = None
        self._expires_at = 0.0
        self.token_requests = 0

    @property
    def store(self) -> TokenStore:
        return self._store

    # -- authorization code ---------------------------------------------------

    def authorize_url(self, state: str) -> str:
        params = {
            "client_id": self._settings.client_id,
            "redirect_uri": self._settings.redirect_uri,
            "response_type": "code",
            "scope": SCOPES,
            "access_duration": str(ACCESS_DURATION_MONTHS),
            "state": state,
        }
        return f"{self._settings.authorize_url}?{urlencode(params)}"

    def exchange_code(self, code: str) -> dict[str, Any]:
        """Exchange an authorization code, persist the refresh token, cache the access token.

        Returns non-secret metadata only (``expires_in``, ``token_type``).
        """
        payload = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self._settings.redirect_uri,
        }
        with self._lock:
            data = self._token_request(payload)
            self._apply(data)
        return {"expires_in": data.get("expires_in"), "token_type": data.get("token_type")}

    # -- access tokens --------------------------------------------------------

    def get_access_token(self, force_refresh: bool = False) -> str:
        with self._lock:
            now = self._time_fn()
            if (
                not force_refresh
                and self._access_token
                and now < self._expires_at - REFRESH_MARGIN_SECONDS
            ):
                return self._access_token
            self._refresh_locked()
            assert self._access_token is not None
            return self._access_token

    def invalidate(self) -> None:
        with self._lock:
            self._access_token = None
            self._expires_at = 0.0

    def _refresh_locked(self) -> None:
        refresh_token = self._load_refresh_token()
        try:
            data = self._refresh_with(refresh_token)
        except InvalidGrant:
            # Another process may have rotated the token since we read it.
            current = self._load_refresh_token()
            if current == refresh_token:
                raise AuthError(
                    "The stored refresh token was rejected (expired after 30 days "
                    f"unused, revoked, or already rotated). {RUN_AUTH_HINT}",
                    {"store": self._store.describe()},
                ) from None
            try:
                data = self._refresh_with(current)
            except InvalidGrant:
                raise AuthError(
                    f"The stored refresh token was rejected. {RUN_AUTH_HINT}",
                    {"store": self._store.describe()},
                ) from None
        self._apply(data)

    def _load_refresh_token(self) -> str:
        try:
            token = self._store.load()
        except Exception as exc:  # noqa: BLE001
            raise AuthError(
                f"Could not read the refresh token ({type(exc).__name__}). {RUN_AUTH_HINT}",
                {"store": self._store.describe()},
            ) from exc
        if not token:
            raise AuthError(
                f"No refresh token stored. {RUN_AUTH_HINT}",
                {"store": self._store.describe()},
            )
        return token

    def _refresh_with(self, refresh_token: str) -> dict[str, Any]:
        return self._token_request(
            {"grant_type": "refresh_token", "refresh_token": refresh_token}
        )

    def _apply(self, data: dict[str, Any]) -> None:
        access = data.get("access_token")
        if not access:
            raise AuthError("Token endpoint response did not contain an access token.")
        new_refresh = data.get("refresh_token")
        if new_refresh:
            # Persist first: the previous refresh token is already invalid.
            try:
                self._store.save(new_refresh)
            except AuthError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise AuthError(
                    "Could not persist the rotated refresh token "
                    f"({type(exc).__name__}). {RUN_AUTH_HINT}",
                    {"store": self._store.describe()},
                ) from exc
        try:
            expires_in = float(data.get("expires_in") or 0)
        except (TypeError, ValueError):
            expires_in = 0.0
        self._access_token = access
        self._expires_at = self._time_fn() + (expires_in or 3600.0)

    def _token_request(self, payload: dict[str, Any]) -> dict[str, Any]:
        body = {
            **payload,
            "client_id": self._settings.client_id,
            "client_secret": self._settings.client_secret.get_secret_value()
            if self._settings.client_secret
            else "",
        }
        self.token_requests += 1
        try:
            response = self._http.post(
                self._settings.token_url,
                json=body,
                headers={"Accept": "application/json"},
            )
        except httpx.TimeoutException as exc:
            raise ServerError("Token request to SolarEdge timed out.") from exc
        except httpx.HTTPError as exc:
            raise ServerError(f"Token request failed ({type(exc).__name__}).") from exc

        try:
            data = response.json()
        except ValueError:
            data = None
        if response.status_code >= 400:
            error = data.get("error") if isinstance(data, dict) else None
            description = data.get("error_description") if isinstance(data, dict) else None
            details = {"status": response.status_code, "error": error}
            if description:
                details["error_description"] = str(description)[:200]
            if error == "invalid_grant":
                raise InvalidGrant("Refresh token or authorization code rejected.", details)
            if response.status_code >= 500:
                raise ServerError(
                    f"SolarEdge token endpoint error ({response.status_code}).", details
                )
            raise AuthError(
                f"Token request rejected ({error or response.status_code}). "
                "Check SOLAREDGE_CLIENT_ID / SOLAREDGE_CLIENT_SECRET / "
                "SOLAREDGE_REDIRECT_URI.",
                details,
            )
        if not isinstance(data, dict):
            raise AuthError("Token endpoint returned an unexpected response.")
        return data
