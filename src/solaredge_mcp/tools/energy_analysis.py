# src/solaredge_mcp/tools/energy_analysis.py
"""energy_analysis: energy balance and derived metrics over a time range."""

from __future__ import annotations

import datetime as dt
from typing import Any

from ..metrics import battery_energy, energy_summary
from ..timeframe import resolve_energy_window


def energy_analysis(
    client: Any,
    site_id: int,
    time_range: str,
    start_date: str | None = None,
    end_date: str | None = None,
    meters: str | None = None,
    now: dt.datetime | None = None,
) -> tuple[dict[str, Any], int]:
    start, end, time_unit = resolve_energy_window(
        time_range, now=now, start_date=start_date, end_date=end_date
    )
    before = client.network_calls
    response = client.get_energy_details(site_id, start, end, time_unit, meters)
    details = response.get("energyDetails", {})
    summary = energy_summary(details)

    # A DC-coupled battery charges straight off the PV DC bus, so that energy
    # never crosses the inverter's AC production meter (`production`). Add the
    # net energy stored in the battery back in to recover the true PV
    # generation the manufacturer's portal reports.
    storage = client.get_storage_data_range(site_id, start, end)
    _augment_with_pv_generation(summary, battery_energy(storage))

    data = {
        "time_range": time_range,
        "start": start,
        "end": end,
        "time_unit": time_unit,
        "summary": summary,
    }
    return data, client.network_calls - before


def _augment_with_pv_generation(
    summary: dict[str, Any], battery: dict[str, Any] | None
) -> None:
    """Add ac_production / battery_net_stored / pv_generation to a summary.

    `pv_generation` = AC production + net energy stored in the battery, which
    matches the SolarEdge portal's PV-production figure for DC-coupled storage.
    With no battery, pv_generation equals AC production.
    """
    production = summary.get("production")
    net_stored = battery["net_stored_wh"] if battery else None
    summary["ac_production"] = production
    summary["battery_net_stored"] = net_stored
    summary["ac_grid_charging"] = battery["ac_grid_charging"] if battery else None
    if production is None:
        summary["pv_generation"] = None
    else:
        summary["pv_generation"] = production + (net_stored or 0)
