# src/solaredge_mcp/tools/diagnosis.py
"""diagnosis: system health from inventory, freshness and (optionally) storage."""

from __future__ import annotations

import datetime as dt
from typing import Any

from ..metrics import battery_soh

# If the site hasn't reported within this many seconds, flag the data as stale.
FRESHNESS_THRESHOLD_SECONDS = 2 * 60 * 60  # 2 hours
DATETIME_FMT = "%Y-%m-%d %H:%M:%S"


def _inverter_health(inventory: dict[str, Any]) -> list[dict[str, Any]]:
    inverters = []
    for inv in inventory.get("inverters", []):
        inverters.append({
            "name": inv.get("name"),
            "model": inv.get("model"),
            "serial_number": inv.get("serialNumber") or inv.get("SN"),
            "cpu_version": inv.get("cpuVersion"),
            "connected_optimizers": inv.get("connectedOptimizers"),
        })
    return inverters


def _data_freshness(last_update: str | None, now: dt.datetime) -> dict[str, Any]:
    if not last_update:
        return {"last_update_time": None, "is_fresh": False, "age_seconds": None}
    try:
        ts = dt.datetime.strptime(last_update, DATETIME_FMT)
    except ValueError:
        return {"last_update_time": last_update, "is_fresh": False, "age_seconds": None}
    age = (now - ts).total_seconds()
    return {
        "last_update_time": last_update,
        "age_seconds": age,
        "is_fresh": age <= FRESHNESS_THRESHOLD_SECONDS,
    }


def _battery_health(storage: dict[str, Any]) -> dict[str, Any] | None:
    batteries = storage.get("batteries", [])
    if not batteries:
        return None
    battery = batteries[0]
    telemetries = battery.get("telemetries", [])
    latest = telemetries[-1] if telemetries else {}
    return {
        "serial_number": battery.get("serialNumber"),
        "model_number": battery.get("modelNumber"),
        "state_of_charge_pct": latest.get("stateOfCharge", latest.get("batteryPercentageState")),
        "battery_state": latest.get("batteryState"),
        "soh": battery_soh(battery.get("nameplate"), latest.get("fullPackEnergyAvailable")),
    }


def _recommendations(
    inverters: list[dict[str, Any]],
    battery: dict[str, Any] | None,
    freshness: dict[str, Any],
) -> list[str]:
    recs: list[str] = []
    if not freshness.get("is_fresh"):
        recs.append("Site data is stale; check the inverter's internet connection.")
    if not inverters:
        recs.append("No inverters found in the inventory; verify site configuration.")
    if battery and battery.get("soh") is not None and battery["soh"] < 0.8:
        recs.append("Battery State of Health is below 80%; consider a service check.")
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
    now = now or dt.datetime.now()
    before = client.network_calls

    inventory = client.get_inventory(site_id).get("Inventory", {})
    overview = client.get_overview(site_id).get("overview", {})
    inverters = _inverter_health(inventory)
    freshness = _data_freshness(overview.get("lastUpdateTime"), now)

    battery: dict[str, Any] | None = None
    if check_type == "comprehensive":
        start = (now - dt.timedelta(days=1)).strftime(DATETIME_FMT)
        end = now.strftime(DATETIME_FMT)
        storage = client.get_storage_data(site_id, start, end).get("storageData", {})
        battery = _battery_health(storage)

    data: dict[str, Any] = {
        "check_type": check_type,
        "inverters": inverters,
        "battery": battery,
        "data_freshness": freshness,
    }
    if include_recommendations:
        data["recommendations"] = _recommendations(inverters, battery, freshness)
    return data, client.network_calls - before
