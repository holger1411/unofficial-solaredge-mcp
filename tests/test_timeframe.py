# tests/test_timeframe.py
import datetime as dt

import pytest

from solaredge_mcp.errors import ValidationError
from solaredge_mcp.timeframe import (
    resolve_energy_window, lookback_dates, storage_windows,
)

NOW = dt.datetime(2026, 6, 1, 12, 0, 0)


def test_today_uses_quarter_hour():
    start, end, unit = resolve_energy_window("today", now=NOW)
    assert start == "2026-06-01 00:00:00"
    assert end == "2026-06-01 12:00:00"
    assert unit == "QUARTER_OF_AN_HOUR"


def test_one_week_uses_hour():
    _, _, unit = resolve_energy_window("1w", now=NOW)
    assert unit == "HOUR"


def test_three_months_uses_day():
    _, _, unit = resolve_energy_window("3m", now=NOW)
    assert unit == "DAY"


def test_custom_requires_both_dates():
    with pytest.raises(ValidationError):
        resolve_energy_window("custom", now=NOW, start_date="2026-05-01")


def test_custom_over_one_year_rejected():
    with pytest.raises(ValidationError):
        resolve_energy_window(
            "custom", now=NOW,
            start_date="2024-01-01 00:00:00", end_date="2026-01-02 00:00:00",
        )


def test_custom_end_before_start_rejected():
    with pytest.raises(ValidationError):
        resolve_energy_window(
            "custom", now=NOW,
            start_date="2026-05-10 00:00:00", end_date="2026-05-01 00:00:00",
        )


def test_invalid_range_rejected():
    with pytest.raises(ValidationError):
        resolve_energy_window("decade", now=NOW)


def test_lookback_dates():
    start, end = lookback_dates(14, now=NOW)
    assert end == "2026-06-01"
    assert start == "2026-05-18"


def test_storage_windows_single_when_within_limit():
    windows = storage_windows("2026-05-01 00:00:00", "2026-05-05 00:00:00")
    assert windows == [("2026-05-01 00:00:00", "2026-05-05 00:00:00")]


def test_storage_windows_chunks_long_range_into_max_7_days():
    windows = storage_windows("2026-05-01 00:00:00", "2026-05-16 12:00:00")
    assert windows == [
        ("2026-05-01 00:00:00", "2026-05-08 00:00:00"),
        ("2026-05-08 00:00:00", "2026-05-15 00:00:00"),
        ("2026-05-15 00:00:00", "2026-05-16 12:00:00"),
    ]
    # contiguous and covering: each chunk <= 7 days
    for s, e in windows:
        span = dt.datetime.fromisoformat(e) - dt.datetime.fromisoformat(s)
        assert span <= dt.timedelta(days=7)
