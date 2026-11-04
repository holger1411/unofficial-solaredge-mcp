# src/solaredge_mcp/client.py
"""HTTP client for the SolarEdge Monitoring API V2 (OAuth Site Access).

The single place that knows about HTTP: adds the bearer token, enforces the
daily credit budget, caches responses by volatility and maps errors. Endpoint
methods return the raw parsed JSON. Tokens are sent only in the
``Authorization`` header — never in URLs, cache keys, logs or error messages.
"""

from __future__ import annotations

import datetime as dt
import threading
from typing import Any, Callable, Sequence

import httpx

from .cache import ResponseCache
from .config import Settings
from .errors import DailyLimitExceeded, ServerError, map_http_status
from .oauth import OAuthClient
from .token_store import build_token_store

# TTLs (seconds) by data volatility. Live data has 15-minute resolution.
TTL_LIVE = 900           # overview, live power/meter/storage windows
TTL_TIMESERIES = 3600    # historical windows (energy, telemetry)
TTL_STATIC = 6 * 3600    # site metadata, devices, lifetime energy

Params = Sequence[tuple[str, Any]]


class SolarEdgeClient:
    def __init__(
        self,
        settings: Settings,
        oauth: OAuthClient | None = None,
        cache: ResponseCache | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._settings = settings
        self._oauth = oauth or OAuthClient(settings, build_token_store(settings))
        self._cache = cache or ResponseCache()
        self._http = http_client or httpx.Client(
            base_url=settings.base_url.rstrip("/"), timeout=settings.request_timeout
        )
        self._lock = threading.Lock()
        self._count_date = dt.date.today()
        self._daily_count = 0
        self.network_calls = 0  # monotonic count of real API calls this process
        self.ratelimit_remaining_minute: str | None = None

    # -- internal -----------------------------------------------------------

    @staticmethod
    def _cache_key(path: str, params: Params) -> str:
        query = "&".join(f"{k}={v}" for k, v in sorted(params, key=lambda kv: (kv[0], str(kv[1]))))
        return f"{path}?{query}"

    def _reserve_daily_slot(self) -> None:
        with self._lock:
            today = dt.date.today()
            if today != self._count_date:
                self._count_date = today
                self._daily_count = 0
            limit = self._settings.daily_request_limit
            if self._daily_count >= limit:
                raise DailyLimitExceeded(
                    f"Daily request budget of {limit} SolarEdge API calls reached "
                    "(SOLAREDGE_DAILY_REQUEST_LIMIT). The free tier allows 2,000 "
                    "credits per month.",
                    {"limit": limit},
                )
            self._daily_count += 1

    def _send(self, path: str, params: Params, force_refresh: bool) -> httpx.Response:
        token = self._oauth.get_access_token(force_refresh=force_refresh)
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        self.network_calls += 1
        try:
            return self._http.get(path, params=list(params), headers=headers)
        except httpx.TimeoutException as exc:
            raise ServerError("Request to SolarEdge timed out.") from exc
        except httpx.HTTPError as exc:
            raise ServerError(f"HTTP request failed ({type(exc).__name__}).") from exc

    def _get(self, path: str, params: Params = (), ttl: float = TTL_LIVE) -> Any:
        params = list(params)
        cache_key = self._cache_key(path, params)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        self._reserve_daily_slot()
        response = self._send(path, params, force_refresh=False)
        if response.status_code == 401:
            # Access token revoked/expired early: refresh once and retry.
            response = self._send(path, params, force_refresh=True)

        remaining = response.headers.get("x-ratelimit-remaining-minute")
        if remaining is not None:
            self.ratelimit_remaining_minute = remaining
        if response.status_code >= 400:
            raise map_http_status(response.status_code, response.text, response.headers)

        try:
            data = response.json()
        except ValueError as exc:
            raise ServerError("SolarEdge returned invalid JSON.") from exc
        self._cache.set(cache_key, data, ttl)
        return data

    def cached(self, key: str, ttl: float, compute: Callable[[], Any]) -> Any:
        """Cache a derived value (e.g. lifetime energy) under a stable key."""
        cache_key = f"derived:{key}"
        value = self._cache.get(cache_key)
        if value is None:
            value = compute()
            if value is not None:
                self._cache.set(cache_key, value, ttl)
        return value

    @staticmethod
    def _window(start: str, end: str) -> list[tuple[str, str]]:
        return [("from", start), ("to", end)]

    # -- endpoints ----------------------------------------------------------

    def get_site(self, site_id: int) -> dict[str, Any]:
        return self._get(f"/sites/{site_id}", ttl=TTL_STATIC)

    def get_overview(
        self,
        site_id: int,
        start: str | None = None,
        end: str | None = None,
        ttl: float = TTL_LIVE,
    ) -> dict[str, Any]:
        """Energy balance; without a window: midnight (site time) until now."""
        params = self._window(start, end) if start and end else []
        return self._get(f"/sites/{site_id}/overview", params, ttl=ttl)

    def get_power(
        self, site_id: int, start: str, end: str, ttl: float = TTL_LIVE
    ) -> dict[str, Any]:
        params = [("resolution", "QUARTER_HOUR"), ("unit", "W"), *self._window(start, end)]
        return self._get(f"/sites/{site_id}/power", params, ttl=ttl)

    def get_energy(
        self,
        site_id: int,
        start: str,
        end: str,
        resolution: str = "DAY",
        ttl: float = TTL_TIMESERIES,
    ) -> dict[str, Any]:
        params = [("resolution", resolution), ("unit", "WH"), *self._window(start, end)]
        return self._get(f"/sites/{site_id}/energy", params, ttl=ttl)

    def get_devices(
        self, site_id: int, types: Sequence[str] = ("INVERTER", "METER", "BATTERY")
    ) -> list[dict[str, Any]]:
        params = [("types", t) for t in types]
        return self._get(f"/sites/{site_id}/devices", params, ttl=TTL_STATIC)

    def _telemetry(
        self, path: str, start: str, end: str, resolution: str, ttl: float
    ) -> dict[str, Any]:
        params = [("resolution", resolution), *self._window(start, end)]
        return self._get(path, params, ttl=ttl)

    def get_meters_telemetry(
        self, site_id: int, start: str, end: str,
        resolution: str = "QUARTER_HOUR", ttl: float = TTL_LIVE,
    ) -> dict[str, Any]:
        return self._telemetry(f"/sites/{site_id}/meters/telemetry", start, end, resolution, ttl)

    def get_storage_telemetry(
        self, site_id: int, start: str, end: str,
        resolution: str = "QUARTER_HOUR", ttl: float = TTL_LIVE,
    ) -> dict[str, Any]:
        return self._telemetry(f"/sites/{site_id}/storage/telemetry", start, end, resolution, ttl)

    def get_inverters_telemetry(
        self, site_id: int, start: str, end: str,
        resolution: str = "HOUR", ttl: float = TTL_TIMESERIES,
    ) -> dict[str, Any]:
        return self._telemetry(
            f"/sites/{site_id}/inverters/telemetry", start, end, resolution, ttl
        )

    def close(self) -> None:
        self._http.close()
