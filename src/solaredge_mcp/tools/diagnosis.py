# src/solaredge_mcp/tools/diagnosis.py
"""diagnosis: system health from site metadata, devices and telemetry (API V2)."""

from __future__ import annotations

import datetime as dt
from typing import Any

from ..errors import ForbiddenError, NotFoundError, ValidationError
from ..metrics import energy_balance, latest_point, safe_ratio
from ..timeframe import ensure_aware, hourly_window, parse_api_timestamp, utcnow

# With hourly telemetry the newest complete bucket is up to ~2 h old.
FRESHNESS_THRESHOLD_SECONDS = 3 * 60 * 60
CHECK_TYPES = ("health", "performance", "comprehensive")
SOH_NOTE = (
    "Battery State of Health is not available in the Monitoring API V2; "
    "estimated_usable_capacity_wh (remainingEnergy / stateOfEnergy) is shown instead."
)
DROPPED_NOTE = (
    "V1-only data (inverter temperature, mode, ground-fault resistance, "
    "optimizer telemetry, battery SoH) is not provided by the Monitoring API V2."
)


def _optional(fetch):
    try:
        return fetch()
    except (NotFoundError, ForbiddenError):
        return None


def _devices(devices: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [d for d in devices or [] if isinstance(d, dict) and d.get("type") == kind]


def _latest(series: dict[str, Any] | None) -> tuple[str | None, float | None]:
    point = latest_point(series)
    return (point[2], point[1]) if point else (None, None)


def _inverters(devices: list[dict[str, Any]], telemetry: dict[str, Any] | None) -> list[dict[str, Any]]:
    per_serial = (telemetry or {}).get("inverters") or {}
    result = []
    for inv in _devices(devices, "INVERTER"):
        serial = inv.get("serialNumber")
        series = per_serial.get(serial) or {}
        ts, power = _latest(series.get("power"))
        result.append({
            "name": inv.get("name"),
            "model": inv.get("model"),
            "serial_number": serial,
            "firmware_version": inv.get("firmwareVersion"),
            "active": inv.get("active"),
            "connected_optimizers": inv.get("connectedOptimizers"),
            "latest_power_w": None if power is None else round(power, 1),
            "latest_telemetry": ts,
        })
    return result


def _meters(devices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "name": m.get("name"),
            "meter_type": m.get("meterType"),
            "form": m.get("form"),
            "serial_number": m.get("serialNumber"),
            "active": m.get("active"),
        }
        for m in _devices(devices, "METER")
    ]


def _batteries(devices: list[dict[str, Any]], telemetry: dict[str, Any] | None) -> list[dict[str, Any]]:
    per_serial = (telemetry or {}).get("storage") or {}
    listed = _devices(devices, "BATTERY")
    serials = [b.get("serialNumber") for b in listed]
    serials += [s for s in per_serial if s not in serials]
    by_serial = {b.get("serialNumber"): b for b in listed}
    result = []
    for serial in serials:
        meta = by_serial.get(serial, {})
        series = per_serial.get(serial) or {}
        ts, soe = _latest(series.get("stateOfEnergy"))
        _, remaining = _latest(series.get("remainingEnergy"))
        capacity = safe_ratio(remaining, soe / 100 if soe else None)
        result.append({
            "name": meta.get("name"),
            "model": meta.get("model"),
            "serial_number": serial,
            "firmware_version": meta.get("firmwareVersion"),
            "active": meta.get("active"),
            "state_of_energy_pct": None if soe is None else round(soe, 1),
            "remaining_energy_wh": None if remaining is None else round(remaining, 1),
            "estimated_usable_capacity_wh": None if capacity is None else round(capacity),
            "soh": None,
            "latest_telemetry": ts,
        })
    return result


def _freshness(timestamps: list[str | None], now: dt.datetime) -> dict[str, Any]:
    parsed = [(parse_api_timestamp(t), t) for t in timestamps if t]
    parsed = [(p, t) for p, t in parsed if p is not None]
    if not parsed:
        return {"last_update_time": None, "is_fresh": False, "age_seconds": None}
    latest, raw = max(parsed, key=lambda x: x[0])
    age = (ensure_aware(now) - latest).total_seconds()
    return {
        "last_update_time": raw,
        "age_seconds": round(age),
        "is_fresh": age <= FRESHNESS_THRESHOLD_SECONDS,
    }


def _recommendations(
    inverters: list[dict[str, Any]],
    batteries: list[dict[str, Any]],
    freshness: dict[str, Any],
    status: str | None,
) -> list[str]:
    recs: list[str] = []
    if status and status.upper() not in ("ACTIVE",):
        recs.append(f"Site status is {status}; check the monitoring portal.")
    if not freshness.get("is_fresh"):
        recs.append("Site data is stale; check the inverter's internet connection.")
    if not inverters:
        recs.append("No inverters found; verify the site configuration and DEVICE_DATA scope.")
    for inv in inverters:
        if inv.get("active") is False:
            recs.append(f"Inverter {inv.get('serial_number')} is reported inactive.")
    for bat in batteries:
        if bat.get("active") is False:
            recs.append(f"Battery {bat.get('serial_number')} is reported inactive.")
    if not recs:
        recs.append("No issues detected.")
    return recs


def diagnosis(
    client: Any,
    site_id: int,
    check_type: str = "comprehensive",
    include_recommendations: bool = True,
    now: dt.datetime | None = None,
) -> tuple[dict[str, Any], int]:
    if check_type not in CHECK_TYPES:
        raise ValidationError(f"Invalid check_type: {check_type!r} (health|performance|comprehensive).")
    now = now or utcnow()
    before = client.network_calls

    site = client.get_site(site_id)
    devices = client.get_devices(site_id) or []
    start, end = hourly_window(now)
    inverter_tel = _optional(lambda: client.get_inverters_telemetry(site_id, start, end, "HOUR"))
    inverters = _inverters(devices, inverter_tel)

    storage_tel = None
    if check_type == "comprehensive":
        storage_tel = _optional(
            lambda: client.get_storage_telemetry(site_id, start, end, "HOUR", ttl=3600)
        )
    batteries = _batteries(devices, storage_tel)

    freshness = _freshness(
        [i["latest_telemetry"] for i in inverters]
        + [b["latest_telemetry"] for b in batteries]
        + [site.get("lastUpdateTime")],
        now,
    )
    status = site.get("status") or site.get("activationStatus")

    data: dict[str, Any] = {
        "check_type": check_type,
        "site": {
            "name": site.get("name"),
            "status": status,
            "peak_power_kwp": site.get("peakPower"),
            "installation_date": site.get("installationDate"),
            "timezone": (site.get("location") or {}).get("timezone"),
        },
        "inverters": inverters,
        "meters": _meters(devices),
        "batteries": batteries if check_type == "comprehensive" else None,
        "data_freshness": freshness,
        "notes": [DROPPED_NOTE] + ([SOH_NOTE] if check_type == "comprehensive" else []),
    }

    if check_type in ("performance", "comprehensive"):
        today = energy_balance(client.get_overview(site_id))
        pv_kwh = today["pv_generation"] / 1000 if today["pv_generation"] is not None else None
        data["performance_today"] = {
            "pv_generation_wh": today["pv_generation"],
            "specific_yield_kwh_per_kwp": (
                None if pv_kwh is None else
                (round(pv_kwh / site["peakPower"], 3) if site.get("peakPower") else None)
            ),
            "self_sufficiency_rate": today["self_sufficiency_rate"],
        }

    if include_recommendations:
        data["recommendations"] = _recommendations(inverters, batteries, freshness, status)
    return data, client.network_calls - before
