# src/solaredge_mcp/tools/live_status.py
"""live_status: a snapshot of current power, flow and battery state."""

from __future__ import annotations

import datetime as dt
from typing import Any

from ..metrics import battery_energy

_TS_FMT = "%Y-%m-%d %H:%M:%S"


def _format_flow(flow: dict[str, Any]) -> dict[str, Any]:
    elements = {}
    for key in ("GRID", "LOAD", "PV", "STORAGE"):
        element = flow.get(key)
        if element is not None:
            elements[key.lower()] = {
                "status": element.get("status"),
                "current_power": element.get("currentPower"),
            }
    return {
        "unit": flow.get("unit"),
        "connections": flow.get("connections", []),
        "elements": elements,
    }


def _format_battery(flow: dict[str, Any]) -> dict[str, Any] | None:
    storage = flow.get("STORAGE")
    if storage is None:
        return None
    return {
        "charge_level_pct": storage.get("chargeLevel"),
        "status": storage.get("status"),
        "critical": storage.get("critical"),
        "current_power": storage.get("currentPower"),
    }


def live_status(
    client: Any, site_id: int, now: dt.datetime | None = None
) -> tuple[dict[str, Any], int]:
    now = now or dt.datetime.now()
    before = client.network_calls
    overview = client.get_overview(site_id).get("overview", {})
    flow = client.get_current_power_flow(site_id).get("siteCurrentPowerFlow", {})

    energy_today = overview.get("lastDayData", {}).get("energy")

    # `energy_today` is AC production; PV that charged the DC-coupled battery is
    # missing from it. Add today's net battery storage to match the portal.
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    storage = client.get_storage_data_range(
        site_id, start.strftime(_TS_FMT), now.strftime(_TS_FMT)
    )
    battery_energy_today = battery_energy(storage)
    net_stored = battery_energy_today["net_stored_wh"] if battery_energy_today else None
    pv_generation_today = (
        None if energy_today is None else energy_today + (net_stored or 0)
    )

    data = {
        "current_power_w": overview.get("currentPower", {}).get("power"),
        "energy_today_wh": energy_today,
        "pv_generation_today_wh": pv_generation_today,
        "battery_net_stored_today_wh": net_stored,
        "energy_this_month_wh": overview.get("lastMonthData", {}).get("energy"),
        "energy_lifetime_wh": overview.get("lifeTimeData", {}).get("energy"),
        "lifetime_revenue": overview.get("lifeTimeData", {}).get("revenue"),
        "last_update_time": overview.get("lastUpdateTime"),
        "power_flow": _format_flow(flow),
        "battery": _format_battery(flow),
    }
    return data, client.network_calls - before
