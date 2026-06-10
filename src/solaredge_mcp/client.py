# src/solaredge_mcp/client.py
"""HTTP client for the SolarEdge Monitoring API.

The single place that knows about HTTP: injects the api_key, enforces the
daily-request limit, caches responses, and maps errors. Endpoint methods return
the raw parsed JSON. The api_key is never part of a cache key or a log line.
"""

from __future__ import annotations

import datetime as dt
import threading
from typing import Any

import httpx

from .cache import ResponseCache
from .config import Settings
from .errors import DailyLimitExceeded, ServerError, map_http_status

# TTLs (seconds) by data volatility.
TTL_LIVE = 120          # overview, currentPowerFlow
TTL_TIMESERIES = 900    # energyDetails, energy, storageData
TTL_STATIC = 3600       # inventory, details


class SolarEdgeClient:
    def __init__(
        self,
        settings: Settings,
        cache: ResponseCache | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._settings = settings
        self._cache = cache or ResponseCache()
        self._http = http_client or httpx.Client(
            base_url=settings.base_url, timeout=settings.request_timeout
        )
        self._lock = threading.Lock()
        self._count_date = dt.date.today()
        self._daily_count = 0
        self.network_calls = 0  # monotonic count of real HTTP calls this process

    # -- internal -----------------------------------------------------------

    def _cache_key(self, path: str, params: dict[str, Any]) -> str:
        items = sorted(params.items())
        query = "&".join(f"{k}={v}" for k, v in items)
        return f"{path}?{query}"

    def _reserve_daily_slot(self) -> None:
        with self._lock:
            today = dt.date.today()
            if today != self._count_date:
                self._count_date = today
                self._daily_count = 0
            if self._daily_count >= self._settings.daily_request_limit:
                raise DailyLimitExceeded(
                    f"Daily request limit of {self._settings.daily_request_limit} reached.",
                    {"limit": self._settings.daily_request_limit},
                )
            self._daily_count += 1

    def _get(
        self, path: str, params: dict[str, Any] | None = None, ttl: float = TTL_LIVE
    ) -> dict[str, Any]:
        params = params or {}
        cache_key = self._cache_key(path, params)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        self._reserve_daily_slot()
        request_params = {**params, "api_key": self._settings.api_key}
        self.network_calls += 1
        try:
            response = self._http.get(path, params=request_params)
        except httpx.TimeoutException as exc:
            raise ServerError("Request to SolarEdge timed out.") from exc
        except httpx.HTTPError as exc:
            # str(exc) can contain the request URL, whose query string holds
            # the api_key — expose only the exception type.
            raise ServerError(f"HTTP request failed ({type(exc).__name__}).") from exc

        if response.status_code >= 400:
            raise map_http_status(response.status_code, response.text)

        data = response.json()
        self._cache.set(cache_key, data, ttl)
        return data

    # -- endpoints ----------------------------------------------------------

    def get_overview(self, site_id: int) -> dict[str, Any]:
        return self._get(f"/site/{site_id}/overview", ttl=TTL_LIVE)

    def get_current_power_flow(self, site_id: int) -> dict[str, Any]:
        return self._get(f"/site/{site_id}/currentPowerFlow", ttl=TTL_LIVE)

    def get_energy_details(
        self,
        site_id: int,
        start_time: str,
        end_time: str,
        time_unit: str,
        meters: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "startTime": start_time,
            "endTime": end_time,
            "timeUnit": time_unit,
        }
        if meters:
            params["meters"] = meters
        return self._get(f"/site/{site_id}/energyDetails", params, ttl=TTL_TIMESERIES)

    def get_energy(
        self, site_id: int, start_date: str, end_date: str, time_unit: str = "DAY"
    ) -> dict[str, Any]:
        params = {"startDate": start_date, "endDate": end_date, "timeUnit": time_unit}
        return self._get(f"/site/{site_id}/energy", params, ttl=TTL_TIMESERIES)

    def get_inventory(self, site_id: int) -> dict[str, Any]:
        return self._get(f"/site/{site_id}/inventory", ttl=TTL_STATIC)

    def get_storage_data(
        self, site_id: int, start_time: str, end_time: str
    ) -> dict[str, Any]:
        params = {"startTime": start_time, "endTime": end_time}
        return self._get(f"/site/{site_id}/storageData", params, ttl=TTL_TIMESERIES)

    def get_storage_data_range(
        self, site_id: int, start_time: str, end_time: str
    ) -> dict[str, Any]:
        """Fetch storageData across a span longer than the API's one-week limit.

        Splits the range into <=7-day windows, fetches each, and stitches the
        per-battery telemetries back together (matched by serial number) in
        chronological order. Returns a `storageData`-shaped dict.
        """
        from .timeframe import storage_windows

        merged: dict[str, dict[str, Any]] = {}
        order: list[str] = []
        for win_start, win_end in storage_windows(start_time, end_time):
            data = self.get_storage_data(site_id, win_start, win_end)
            for battery in data.get("storageData", {}).get("batteries", []):
                serial = battery.get("serialNumber") or ""
                if serial not in merged:
                    merged[serial] = {**battery, "telemetries": []}
                    order.append(serial)
                merged[serial]["telemetries"].extend(battery.get("telemetries", []))
        return {"batteries": [merged[s] for s in order]}

    def get_details(self, site_id: int) -> dict[str, Any]:
        return self._get(f"/site/{site_id}/details", ttl=TTL_STATIC)

    def close(self) -> None:
        self._http.close()
