# src/solaredge_mcp/tools/forecast.py
"""forecast: heuristic production estimate from historical daily energy (/energy DAY)."""

from __future__ import annotations

import datetime as dt
from typing import Any

from ..errors import ValidationError
from ..metrics import series_points
from ..timeframe import floor_hour, iso_z, split_windows, utcnow

_HORIZON_DAYS = {"daily": 1, "weekly": 7}
_DAY_SPAN_LIMIT = dt.timedelta(days=28)  # DAY resolution allows at most one month


def forecast(
    client: Any,
    site_id: int,
    forecast_type: str = "daily",
    lookback_days: int = 14,
    now: dt.datetime | None = None,
) -> tuple[dict[str, Any], int]:
    if forecast_type not in _HORIZON_DAYS:
        raise ValidationError(f"Invalid forecast_type: {forecast_type!r} (daily|weekly).")
    if not 1 <= lookback_days <= 365:
        raise ValidationError("lookback_days must be between 1 and 365.")

    before = client.network_calls
    end = floor_hour(now or utcnow())
    start = end - dt.timedelta(days=lookback_days)

    daily: dict[dt.date, float] = {}
    for win_start, win_end in split_windows(start, end, _DAY_SPAN_LIMIT):
        payload = client.get_energy(site_id, iso_z(win_start), iso_z(win_end), "DAY")
        for ts, value, _ in series_points(payload):
            local_today = end.astimezone(ts.tzinfo).date()
            # Skip the partial first day (bucket starts before the window) and today.
            if ts < start or ts.date() >= local_today:
                continue
            daily[ts.date()] = value

    values = list(daily.values())
    avg = sum(values) / len(values) if values else None
    horizon = _HORIZON_DAYS[forecast_type]
    data = {
        "method": "historical_average",
        "forecast_type": forecast_type,
        "lookback_days": lookback_days,
        "days_with_data": len(values),
        "avg_daily_production_wh": None if avg is None else round(avg, 1),
        "estimated_production_wh": None if avg is None else round(avg * horizon, 1),
        "unit": "Wh",
        "note": "Heuristic estimate from the historical daily average of complete days; "
                "no weather data. The SolarEdge API has no forecast endpoint.",
    }
    return data, client.network_calls - before
