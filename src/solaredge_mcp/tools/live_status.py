# src/solaredge_mcp/tools/live_status.py
"""live_status: latest 15-minute snapshot of power flow, battery and today's energy.

The V2 free tier has no live power flow (``currentPowerFlow`` is Advanced
Monitoring only), so the snapshot is built from 15-minute averages:

- ``/overview``           → today's energy balance (midnight site time → now)
- ``/power``              → PV power (QUARTER_HOUR, last hour)
- ``/meters/telemetry``   → grid import/export (+ consumption meter if present)
- ``/storage/telemetry``  → battery charge/discharge power and state of energy
- lifetime energy         → ``/sites/{id}`` + ``/energy`` YEAR buckets, cached 6 h
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Callable

from ..client import TTL_STATIC
from ..errors import ForbiddenError, NotFoundError, SolarEdgeError
from ..metrics import latest_point, normalize_overview, series_points, sum_latest
from ..timeframe import iso_z, live_window, parse_api_timestamp, utcnow

NOTE = "15-minute averages; the V2 free tier has no live power flow."
IDLE_THRESHOLD_W = 1.0


def _optional(fetch: Callable[[], dict[str, Any]]) -> dict[str, Any] | None:
    """Fetch data a site may legitimately lack (no meter/battery, scope/tier gate)."""
    try:
        return fetch()
    except (NotFoundError, ForbiddenError):
        return None


def _meter_series(payload: dict[str, Any] | None, key: str) -> list[dict[str, Any]]:
    meters = (payload or {}).get("meters") or {}
    return [m[key] for m in meters.values() if isinstance(m, dict) and key in m]


def _storage_series(payload: dict[str, Any] | None, key: str) -> list[dict[str, Any]]:
    batteries = (payload or {}).get("storage") or {}
    return [b[key] for b in batteries.values() if isinstance(b, dict) and key in b]


def lifetime_energy_wh(
    client: Any, site_id: int, now: dt.datetime | None = None
) -> float | None:
    """Sum of yearly ``/energy`` buckets since the installation date (cached 6 h)."""

    def compute() -> float | None:
        site = client.get_site(site_id)
        installed = parse_api_timestamp(site.get("installationDate"))
        if installed is None:
            return None
        payload = client.get_energy(
            site_id, iso_z(installed), iso_z(now or utcnow()), resolution="YEAR",
            ttl=TTL_STATIC,
        )
        points = series_points(payload)
        return sum(v for _, v, _ in points) if points else None

    return client.cached(f"lifetime_energy:{site_id}", TTL_STATIC, compute)


def _battery(
    storage: dict[str, Any] | None,
    charge: float | None,
    discharge: float | None,
    at: dt.datetime | None,
) -> dict[str, Any] | None:
    if not (storage or {}).get("storage"):
        return None
    levels = [
        p[1]
        for p in (latest_point(s, at) for s in _storage_series(storage, "stateOfEnergy"))
        if p is not None
    ]
    net = None
    if charge is not None or discharge is not None:
        net = (charge or 0.0) - (discharge or 0.0)
    if net is None or abs(net) < IDLE_THRESHOLD_W:
        status = "idle"
    else:
        status = "charging" if net > 0 else "discharging"
    return {
        "charge_level_pct": round(sum(levels) / len(levels), 1) if levels else None,
        "status": status,
        "current_power_w": _r(net),
    }


def _r(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def live_status(
    client: Any, site_id: int, now: dt.datetime | None = None
) -> tuple[dict[str, Any], int]:
    before = client.network_calls
    start, end = live_window(now)

    overview = normalize_overview(client.get_overview(site_id))
    power = client.get_power(site_id, start, end)
    meters = _optional(lambda: client.get_meters_telemetry(site_id, start, end))
    storage = _optional(lambda: client.get_storage_telemetry(site_id, start, end))

    pv_point = latest_point(power)
    at = pv_point[0] if pv_point else None
    pv = pv_point[1] if pv_point else None

    grid_import = sum_latest(_meter_series(meters, "importPower"), at)
    grid_export = sum_latest(_meter_series(meters, "exportPower"), at)
    charge = sum_latest(_storage_series(storage, "chargePower"), at)
    discharge = sum_latest(_storage_series(storage, "dischargePower"), at)
    load = sum_latest(_meter_series(meters, "consumptionPower"), at)
    if load is None and pv is not None:
        load = max(
            0.0,
            pv + (grid_import or 0.0) + (discharge or 0.0)
            - (grid_export or 0.0) - (charge or 0.0),
        )

    timestamp = pv_point[2] if pv_point else None
    if timestamp is None:
        series = (
            _meter_series(meters, "importPower")
            + _meter_series(meters, "consumptionPower")
            + _storage_series(storage, "chargePower")
        )
        latest = [p for p in (latest_point(s) for s in series) if p is not None]
        if latest:
            timestamp = max(latest, key=lambda p: p[0])[2]

    try:
        lifetime = lifetime_energy_wh(client, site_id, now)
    except SolarEdgeError:
        lifetime = None  # optional extra; never fail the snapshot over it

    data = {
        "data_resolution": "QUARTER_HOUR",
        "note": NOTE,
        "timestamp": timestamp,
        "current_power_w": _r(pv),
        "power_flow": {
            "pv_w": _r(pv),
            "load_w": _r(load),
            "grid_import_w": _r(grid_import),
            "grid_export_w": _r(grid_export),
            "battery_charge_w": _r(charge),
            "battery_discharge_w": _r(discharge),
        },
        "battery": _battery(storage, charge, discharge, at),
        "energy_today_wh": _r(overview["pv_generation_wh"]),
        "pv_generation_today_wh": _r(overview["pv_generation_wh"]),
        "consumption_today_wh": _r(overview["consumption_wh"]),
        "self_consumption_today_wh": _r(overview["self_consumption_wh"]),
        "feed_in_today_wh": _r(overview["feed_in_wh"]),
        "grid_import_today_wh": _r(overview["grid_import_wh"]),
        "battery_charged_today_wh": _r(overview["to_storage_wh"]),
        "battery_discharged_today_wh": _r(overview["from_storage_wh"]),
        "energy_lifetime_wh": _r(lifetime),
    }
    return data, client.network_calls - before
