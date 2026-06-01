# src/solaredge_mcp/tools/energy_analysis.py
"""energy_analysis: energy balance and derived metrics over a time range."""

from __future__ import annotations

import datetime as dt
from typing import Any

from ..metrics import energy_summary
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

    data = {
        "time_range": time_range,
        "start": start,
        "end": end,
        "time_unit": time_unit,
        "summary": energy_summary(details),
    }
    return data, client.network_calls - before
