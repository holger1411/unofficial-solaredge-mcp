# src/solaredge_mcp/tools/forecast.py
"""forecast: heuristic production estimate from historical daily energy."""

from __future__ import annotations

import datetime as dt
from typing import Any

from ..timeframe import lookback_dates

_HORIZON_DAYS = {"daily": 1, "weekly": 7}


def forecast(
    client: Any,
    site_id: int,
    forecast_type: str = "daily",
    lookback_days: int = 14,
    now: dt.datetime | None = None,
) -> tuple[dict[str, Any], int]:
    start_date, end_date = lookback_dates(lookback_days, now=now)
    before = client.network_calls
    response = client.get_energy(site_id, start_date, end_date, time_unit="DAY")
    energy = response.get("energy", {})

    daily = [v["value"] for v in energy.get("values", []) if v.get("value") is not None]
    avg = sum(daily) / len(daily) if daily else None
    horizon = _HORIZON_DAYS.get(forecast_type, 1)
    estimate = avg * horizon if avg is not None else None

    data = {
        "method": "historical_average",
        "forecast_type": forecast_type,
        "lookback_days": lookback_days,
        "days_with_data": len(daily),
        "avg_daily_production_wh": avg,
        "estimated_production_wh": estimate,
        "unit": energy.get("unit"),
        "note": "Heuristic estimate from historical average; no weather data.",
    }
    return data, client.network_calls - before
