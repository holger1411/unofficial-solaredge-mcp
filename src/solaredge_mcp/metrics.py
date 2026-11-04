# src/solaredge_mcp/metrics.py
"""Parsing and derived metrics for Monitoring API V2 payloads."""

from __future__ import annotations

import datetime as dt
from typing import Any, Iterable

from .timeframe import parse_api_timestamp

_ENERGY_FACTORS = {"WH": 1.0, "KWH": 1e3, "MWH": 1e6, "GWH": 1e9}
_POWER_FACTORS = {"W": 1.0, "KW": 1e3, "MW": 1e6, "GW": 1e9}


def safe_ratio(numerator: float | None, denominator: float | None) -> float | None:
    """Return numerator/denominator, or None if either is missing or denominator is 0."""
    if not denominator or numerator is None:
        return None
    return numerator / denominator


def unit_factor(unit: str | None) -> float:
    """Factor converting a V2 power/energy unit to W / Wh (unknown units: 1)."""
    key = (unit or "").upper()
    return _ENERGY_FACTORS.get(key) or _POWER_FACTORS.get(key) or 1.0


def to_base(value: Any, unit: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value) * unit_factor(unit)
    except (TypeError, ValueError):
        return None


def series_points(series: dict[str, Any] | None) -> list[tuple[dt.datetime, float, str]]:
    """Non-null points of a ``{unit, values:[{timestamp, value}]}`` series in W/Wh/%, sorted.

    Returns (parsed timestamp, value, original timestamp string).
    """
    if not isinstance(series, dict):
        return []
    unit = (series.get("unit") or "").upper()
    raw = [
        (parse_api_timestamp(p.get("timestamp")), p.get("value"), p.get("timestamp"))
        for p in series.get("values") or []
        if isinstance(p, dict) and p.get("value") is not None
    ]
    raw = [(ts, v, s) for ts, v, s in raw if ts is not None]
    if unit.startswith("PERCENTAGE"):
        values = [float(v) for _, v, _ in raw]
        # Observed live: "PERCENTAGE" carries a 0..1 fraction; "PERCENTAGE_100"
        # (and older docs) a 0..100 value.
        factor = 100.0 if unit == "PERCENTAGE" and values and max(values) <= 1.0 else 1.0
        points = [(ts, float(v) * factor, s) for ts, v, s in raw]
    else:
        factor = unit_factor(unit)
        points = [(ts, float(v) * factor, s) for ts, v, s in raw]
    points.sort(key=lambda p: p[0])
    return points


def latest_point(
    series: dict[str, Any] | None, at: dt.datetime | None = None
) -> tuple[dt.datetime, float, str] | None:
    """The point at ``at`` if present, otherwise the latest non-null point."""
    points = series_points(series)
    if not points:
        return None
    if at is not None:
        for point in points:
            if point[0] == at:
                return point
    return points[-1]


def series_total(series: dict[str, Any] | None) -> float | None:
    points = series_points(series)
    if not points:
        return None
    return sum(v for _, v, _ in points)


def sum_latest(
    series_list: Iterable[dict[str, Any] | None], at: dt.datetime | None = None
) -> float | None:
    """Sum of the latest values over several series (None if none has data)."""
    values = [p[1] for p in (latest_point(s, at) for s in series_list) if p is not None]
    return sum(values) if values else None


def normalize_overview(overview: dict[str, Any]) -> dict[str, Any]:
    """Flatten an ``/overview`` payload into Wh values (per-block units normalized).

    ``production.total`` is true PV generation (it already contains ``toStorage``).
    """
    production = overview.get("production") or {}
    consumption = overview.get("consumption") or {}
    p_unit, c_unit = production.get("unit"), consumption.get("unit")
    return {
        "pv_generation_wh": to_base(production.get("total"), p_unit),
        "self_consumption_wh": to_base(production.get("toSelfConsumption"), p_unit),
        "to_storage_wh": to_base(production.get("toStorage"), p_unit),
        "feed_in_wh": to_base(production.get("toGrid"), p_unit),
        "consumption_wh": to_base(consumption.get("total"), c_unit),
        "from_pv_wh": to_base(consumption.get("fromPv"), c_unit),
        "from_storage_wh": to_base(consumption.get("fromStorage"), c_unit),
        "grid_import_wh": to_base(consumption.get("fromGrid"), c_unit),
    }


def energy_balance(overview: dict[str, Any]) -> dict[str, Any]:
    """Energy balance plus self-consumption rate and self-sufficiency (autarky).

    - self-consumption rate = PV used on site (directly or via the battery) / PV generation
    - self-sufficiency     = consumption not drawn from the grid / consumption
    """
    o = normalize_overview(overview)
    pv, consumption, grid = o["pv_generation_wh"], o["consumption_wh"], o["grid_import_wh"]
    pv_used = None
    if pv is not None and o["feed_in_wh"] is not None:
        pv_used = pv - o["feed_in_wh"]
    self_supplied = None
    if consumption is not None and grid is not None:
        self_supplied = consumption - grid
    return {
        "unit": "Wh",
        "pv_generation": pv,
        "consumption": consumption,
        "self_consumption": o["self_consumption_wh"],
        "feed_in": o["feed_in_wh"],
        "grid_import": grid,
        "battery_charged": o["to_storage_wh"],
        "battery_discharged": o["from_storage_wh"],
        "self_consumption_rate": safe_ratio(pv_used, pv),
        "self_sufficiency_rate": safe_ratio(self_supplied, consumption),
    }


def measurement_values(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalized ``[{timestamp, value_wh}]`` from a Measurements envelope (nulls kept)."""
    unit = payload.get("unit")
    return [
        {"timestamp": p.get("timestamp"), "value": to_base(p.get("value"), unit)}
        for p in payload.get("values") or []
        if isinstance(p, dict)
    ]
