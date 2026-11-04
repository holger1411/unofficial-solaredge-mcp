# src/solaredge_mcp/tools/energy_analysis.py
"""energy_analysis: energy balance and derived metrics over a time range.

Uses one ``/overview`` call with a ``from``/``to`` window (ISO-8601 instants).
``today`` uses the parameterless overview (midnight site time → now), which is
shared with ``live_status``'s cache.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from ..client import TTL_TIMESERIES
from ..errors import ValidationError
from ..metrics import energy_balance
from ..timeframe import floor_quarter_hour, iso_z, resolve_range, site_zone, utcnow

TIME_RANGES = ("today", "1d", "1w", "1m", "3m", "1y", "custom")
NOTE = (
    "pv_generation is true PV generation including energy that went into the "
    "battery (SolarEdge app figure). self_consumption is PV used directly; "
    "self_consumption_rate counts all PV not fed into the grid."
)


def energy_analysis(
    client: Any,
    site_id: int,
    time_range: str = "1w",
    start_date: str | None = None,
    end_date: str | None = None,
    now: dt.datetime | None = None,
) -> tuple[dict[str, Any], int]:
    if time_range not in TIME_RANGES:
        raise ValidationError(
            f"Invalid time_range: {time_range!r} ({'|'.join(TIME_RANGES)})."
        )
    before = client.network_calls
    if time_range == "today":
        overview = client.get_overview(site_id)
        start = end = None
    else:
        tz = dt.timezone.utc
        if time_range == "custom":
            tz = site_zone(((client.get_site(site_id).get("location") or {}).get("timezone")))
        # Align "now" to the 15-minute grid so repeated calls hit the cache.
        anchor = floor_quarter_hour(now or utcnow())
        start_dt, end_dt = resolve_range(time_range, anchor, start_date, end_date, tz)
        start, end = iso_z(start_dt), iso_z(end_dt)
        overview = client.get_overview(site_id, start, end, ttl=TTL_TIMESERIES)

    data = {
        "time_range": time_range,
        "start": start,
        "end": end,
        "summary": energy_balance(overview),
        "note": NOTE,
    }
    return data, client.network_calls - before
