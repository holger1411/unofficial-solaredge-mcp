# src/solaredge_mcp/tools/live_status.py
"""live_status: a snapshot of current power, flow and battery state."""

from __future__ import annotations

from typing import Any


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


def live_status(client: Any, site_id: int) -> tuple[dict[str, Any], int]:
    before = client.network_calls
    overview = client.get_overview(site_id).get("overview", {})
    flow = client.get_current_power_flow(site_id).get("siteCurrentPowerFlow", {})

    data = {
        "current_power_w": overview.get("currentPower", {}).get("power"),
        "energy_today_wh": overview.get("lastDayData", {}).get("energy"),
        "energy_this_month_wh": overview.get("lastMonthData", {}).get("energy"),
        "energy_lifetime_wh": overview.get("lifeTimeData", {}).get("energy"),
        "lifetime_revenue": overview.get("lifeTimeData", {}).get("revenue"),
        "last_update_time": overview.get("lastUpdateTime"),
        "power_flow": _format_flow(flow),
        "battery": _format_battery(flow),
    }
    return data, client.network_calls - before
