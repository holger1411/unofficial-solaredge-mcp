# src/solaredge_mcp/metrics.py
"""Derived metrics computed from raw SolarEdge responses."""

from __future__ import annotations

import datetime as dt
from typing import Any

_TS_FMT = "%Y-%m-%d %H:%M:%S"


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


def battery_energy(storage: dict[str, Any]) -> dict[str, Any] | None:
    """Integrate battery telemetry power into charged / discharged / net Wh.

    `storage` is the `storageData` value (with a `batteries` list). The
    SolarEdge `lifeTimeEnergyCharged/Discharged` counters are unreliable
    (often static), so we integrate the per-telemetry `power` (W, positive =
    charging) over time using the trapezoidal rule. Each interval is bucketed
    by the sign of its average power. Returns None when no battery telemetry
    is available.

    For a DC-coupled battery, `net_stored_wh` is the PV energy that has gone
    into the battery and not yet returned as AC production — the amount the
    inverter's AC production meter cannot see. `ac_grid_charging` flags whether
    any charge came from the grid (AC), in which case net storage overstates
    the PV contribution.
    """
    charged = discharged = 0.0
    ac_grid = False
    found_telemetry = False
    for battery in storage.get("batteries", []):
        telemetries = battery.get("telemetries", [])
        prev_ts: dt.datetime | None = None
        prev_power: float | None = None
        for tel in telemetries:
            if tel.get("ACGridCharging"):
                ac_grid = True
            power = tel.get("power")
            stamp = tel.get("timeStamp")
            if power is None or stamp is None:
                continue
            try:
                ts = dt.datetime.strptime(stamp, _TS_FMT)
            except ValueError:
                continue
            found_telemetry = True
            if prev_ts is not None and prev_power is not None:
                hours = (ts - prev_ts).total_seconds() / 3600.0
                avg = (power + prev_power) / 2.0
                energy = avg * hours
                if energy > 0:
                    charged += energy
                elif energy < 0:
                    discharged += -energy
            prev_ts, prev_power = ts, power

    if not found_telemetry:
        return None
    return {
        "charged_wh": round(charged, 1),
        "discharged_wh": round(discharged, 1),
        "net_stored_wh": round(charged - discharged, 1),
        "ac_grid_charging": ac_grid,
    }


def battery_soh(
    nameplate: float | None, full_pack_energy_available: float | None
) -> float | None:
    """Approximate battery State of Health = available / nameplate capacity."""
    return safe_ratio(full_pack_energy_available, nameplate)
