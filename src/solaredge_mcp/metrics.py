# src/solaredge_mcp/metrics.py
"""Derived metrics computed from raw SolarEdge responses."""

from __future__ import annotations

from typing import Any


def safe_ratio(numerator: float | None, denominator: float | None) -> float | None:
    """Return numerator/denominator, or None if denominator is falsy/None."""
    if not denominator:
        return None
    if numerator is None:
        return None
    return numerator / denominator


def sum_meter_values(meter: dict[str, Any]) -> float:
    """Sum a meter's data points, skipping missing/None values."""
    return sum(
        point["value"]
        for point in meter.get("values", [])
        if point.get("value") is not None
    )


def energy_summary(energy_details: dict[str, Any]) -> dict[str, Any]:
    """Summarize an `energyDetails` payload into totals and ratios.

    `energy_details` is the value of the response's `energyDetails` key.
    Meters absent from the payload yield None (e.g. production-only sites).
    """
    totals: dict[str, float] = {
        meter["type"]: sum_meter_values(meter)
        for meter in energy_details.get("meters", [])
    }
    production = totals.get("Production")
    consumption = totals.get("Consumption")
    self_consumption = totals.get("SelfConsumption")

    return {
        "unit": energy_details.get("unit"),
        "production": production,
        "consumption": consumption,
        "self_consumption": self_consumption,
        "feed_in": totals.get("FeedIn"),
        "purchased": totals.get("Purchased"),
        "self_consumption_rate": safe_ratio(self_consumption, production),
        "self_sufficiency_rate": safe_ratio(self_consumption, consumption),
    }


def battery_soh(
    nameplate: float | None, full_pack_energy_available: float | None
) -> float | None:
    """Approximate battery State of Health = available / nameplate capacity."""
    return safe_ratio(full_pack_energy_available, nameplate)
