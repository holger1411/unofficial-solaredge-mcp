# src/solaredge_mcp/timeframe.py
"""Translate user-facing time ranges into SolarEdge API parameters.

SolarEdge resolution limits (energyDetails / energy):
  - QUARTER_OF_AN_HOUR / HOUR : period <= 1 month
  - DAY                       : period <= 1 year
We pick the finest resolution allowed for the requested span.
"""

from __future__ import annotations

import datetime as dt

from .errors import ValidationError

DATETIME_FMT = "%Y-%m-%d %H:%M:%S"
DATE_FMT = "%Y-%m-%d"

_RELATIVE = {
    "1d": dt.timedelta(days=1),
    "1w": dt.timedelta(days=7),
    "1m": dt.timedelta(days=30),
    "3m": dt.timedelta(days=90),
    "1y": dt.timedelta(days=365),
}


def _parse(value: str) -> dt.datetime:
    try:
        return dt.datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValidationError(f"Invalid datetime: {value!r}") from exc


def _select_time_unit(start: dt.datetime, end: dt.datetime) -> str:
    span = end - start
    if span <= dt.timedelta(days=2):
        return "QUARTER_OF_AN_HOUR"
    if span <= dt.timedelta(days=30):
        return "HOUR"
    if span <= dt.timedelta(days=365):
        return "DAY"
    raise ValidationError("Time range too large: maximum is 365 days.")


def resolve_energy_window(
    time_range: str,
    now: dt.datetime | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> tuple[str, str, str]:
    """Return (startTime, endTime, timeUnit) formatted for energyDetails."""
    now = now or dt.datetime.now()

    if time_range == "today":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = now
    elif time_range in _RELATIVE:
        start = now - _RELATIVE[time_range]
        end = now
    elif time_range == "custom":
        if not start_date or not end_date:
            raise ValidationError("custom range requires start_date and end_date.")
        start = _parse(start_date)
        end = _parse(end_date)
    else:
        raise ValidationError(f"Invalid time_range: {time_range!r}")

    if end <= start:
        raise ValidationError("end must be after start.")

    time_unit = _select_time_unit(start, end)
    return start.strftime(DATETIME_FMT), end.strftime(DATETIME_FMT), time_unit


def storage_windows(
    start_time: str, end_time: str, max_days: int = 7
) -> list[tuple[str, str]]:
    """Split [start_time, end_time] into contiguous windows of at most max_days.

    The SolarEdge storageData endpoint accepts at most a one-week span per call,
    so longer ranges must be fetched in chunks and stitched back together.
    """
    start = dt.datetime.strptime(start_time, DATETIME_FMT)
    end = dt.datetime.strptime(end_time, DATETIME_FMT)
    step = dt.timedelta(days=max_days)
    windows: list[tuple[str, str]] = []
    cursor = start
    while cursor < end:
        chunk_end = min(cursor + step, end)
        windows.append((cursor.strftime(DATETIME_FMT), chunk_end.strftime(DATETIME_FMT)))
        cursor = chunk_end
    return windows


def lookback_dates(
    lookback_days: int, now: dt.datetime | None = None
) -> tuple[str, str]:
    """Return (startDate, endDate) date strings for the Site Energy endpoint."""
    now = now or dt.datetime.now()
    end = now.date()
    start = end - dt.timedelta(days=lookback_days)
    return start.strftime(DATE_FMT), end.strftime(DATE_FMT)
