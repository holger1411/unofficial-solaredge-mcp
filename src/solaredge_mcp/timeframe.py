# src/solaredge_mcp/timeframe.py
"""Time-window helpers for the Monitoring API V2.

V2 requires ``from``/``to`` as ISO-8601 *instants* (e.g. ``2026-11-04T08:57:30Z``);
local times without an offset are rejected with HTTP 400. Response timestamps
carry the site's UTC offset.

Span limits per resolution (``/power``, ``/energy``, telemetry):
  QUARTER_HOUR <= 12 h · HOUR <= 24 h · DAY <= 1 month · YEAR unlimited.
"""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .errors import ValidationError

UTC = dt.timezone.utc

_RELATIVE = {
    "1d": dt.timedelta(days=1),
    "1w": dt.timedelta(days=7),
    "1m": dt.timedelta(days=30),
    "3m": dt.timedelta(days=90),
    "1y": dt.timedelta(days=365),
}
MAX_SPAN = dt.timedelta(days=366)


def utcnow() -> dt.datetime:
    return dt.datetime.now(UTC)


def ensure_aware(value: dt.datetime) -> dt.datetime:
    """Treat naive datetimes as UTC."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def iso_z(value: dt.datetime) -> str:
    """Format as an ISO-8601 UTC instant with second precision: ``YYYY-MM-DDTHH:MM:SSZ``."""
    return ensure_aware(value).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_api_timestamp(value: str | None) -> dt.datetime | None:
    """Parse an API timestamp (``2026-11-04T08:45:00+01:00`` or ``...Z``)."""
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return ensure_aware(parsed)


def floor_quarter_hour(value: dt.datetime) -> dt.datetime:
    value = ensure_aware(value).astimezone(UTC)
    return value.replace(minute=value.minute - value.minute % 15, second=0, microsecond=0)


def floor_hour(value: dt.datetime) -> dt.datetime:
    return ensure_aware(value).astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def live_window(
    now: dt.datetime | None = None, span: dt.timedelta = dt.timedelta(hours=1)
) -> tuple[str, str]:
    """Last ``span`` up to the latest quarter-hour boundary, as ISO-Z strings.

    Aligning ``to`` to the 15-minute grid keeps the request (and therefore its
    cache key) stable within a bucket, so repeated calls cost no credits.
    """
    end = floor_quarter_hour(now or utcnow())
    return iso_z(end - span), iso_z(end)


def hourly_window(
    now: dt.datetime | None = None, span: dt.timedelta = dt.timedelta(hours=24)
) -> tuple[str, str]:
    """Last ``span`` up to the latest full hour, as ISO-Z strings."""
    end = floor_hour(now or utcnow())
    return iso_z(end - span), iso_z(end)


def site_zone(timezone_name: str | None) -> dt.tzinfo:
    if timezone_name:
        try:
            return ZoneInfo(timezone_name)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return UTC


def parse_user_datetime(value: str, tz: dt.tzinfo) -> dt.datetime:
    """Parse ``YYYY-MM-DD[ HH:MM[:SS]]`` or ISO-8601; naive values are in ``tz``."""
    try:
        parsed = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationError(f"Invalid datetime: {value!r}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=tz)
    return parsed


def resolve_range(
    time_range: str,
    now: dt.datetime | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    tz: dt.tzinfo = UTC,
) -> tuple[dt.datetime, dt.datetime]:
    """Return an aware (start, end) for a user-facing range (not ``today``)."""
    now = ensure_aware(now or utcnow())
    if time_range in _RELATIVE:
        start, end = now - _RELATIVE[time_range], now
    elif time_range == "custom":
        if not start_date or not end_date:
            raise ValidationError("custom range requires start_date and end_date.")
        start = parse_user_datetime(start_date, tz)
        end = parse_user_datetime(end_date, tz)
    else:
        raise ValidationError(f"Invalid time_range: {time_range!r}")
    if end <= start:
        raise ValidationError("end must be after start.")
    if end - start > MAX_SPAN:
        raise ValidationError("Time range too large: maximum is 366 days.")
    return start, end


def split_windows(
    start: dt.datetime, end: dt.datetime, max_span: dt.timedelta
) -> list[tuple[dt.datetime, dt.datetime]]:
    """Split [start, end] into contiguous windows of at most ``max_span``."""
    windows: list[tuple[dt.datetime, dt.datetime]] = []
    cursor = start
    while cursor < end:
        chunk_end = min(cursor + max_span, end)
        windows.append((cursor, chunk_end))
        cursor = chunk_end
    return windows
