# tests/test_timeframe.py
import datetime as dt

import pytest

from solaredge_mcp.errors import ValidationError
from solaredge_mcp.timeframe import (
    hourly_window, iso_z, live_window, parse_api_timestamp, resolve_range, site_zone,
    split_windows,
)

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 11, 4, 10, 7, 31, tzinfo=UTC)


def test_iso_z_converts_offsets_to_utc_instants():
    berlin = dt.datetime(2026, 11, 4, 9, 57, 30, tzinfo=dt.timezone(dt.timedelta(hours=1)))
    assert iso_z(berlin) == "2026-11-04T08:57:30Z"
    assert iso_z(dt.datetime(2026, 11, 4, 8, 57, 30)) == "2026-11-04T08:57:30Z"


def test_live_window_is_last_hour_aligned_to_quarter_hour():
    assert live_window(NOW) == ("2026-11-04T09:00:00Z", "2026-11-04T10:00:00Z")
    # Stable within the same 15-minute bucket -> stable cache key.
    assert live_window(NOW + dt.timedelta(minutes=7)) == live_window(NOW)


def test_hourly_window():
    assert hourly_window(NOW) == ("2026-11-03T10:00:00Z", "2026-11-04T10:00:00Z")


def test_parse_api_timestamp_keeps_offset():
    ts = parse_api_timestamp("2026-11-04T08:45:00+01:00")
    assert ts.utcoffset() == dt.timedelta(hours=1)
    assert parse_api_timestamp("2026-11-04T07:45:00Z") == ts
    assert parse_api_timestamp("garbage") is None


def test_resolve_relative_range():
    start, end = resolve_range("1w", NOW)
    assert end - start == dt.timedelta(days=7)


def test_resolve_custom_naive_dates_use_site_timezone():
    start, end = resolve_range("custom", NOW, "2026-11-01", "2026-11-02 12:00:00", site_zone("Europe/Berlin"))
    assert iso_z(start) == "2026-10-31T23:00:00Z"
    assert iso_z(end) == "2026-11-02T11:00:00Z"


@pytest.mark.parametrize("args", [
    ("bogus", None, None), ("custom", None, None), ("custom", "2026-11-02", "2026-11-01"),
    ("custom", "2024-01-01", "2026-01-01"), ("custom", "nope", "2026-01-01"),
])
def test_resolve_invalid(args):
    with pytest.raises(ValidationError):
        resolve_range(args[0], NOW, args[1], args[2])


def test_site_zone_fallback_is_utc():
    assert site_zone(None) is UTC
    assert site_zone("Not/AZone") is UTC


def test_split_windows():
    start = NOW
    windows = split_windows(start, start + dt.timedelta(days=60), dt.timedelta(days=28))
    assert len(windows) == 3
    assert windows[0][0] == start and windows[-1][1] == start + dt.timedelta(days=60)
