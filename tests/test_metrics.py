# tests/test_metrics.py
import pytest

from solaredge_mcp.metrics import (
    energy_balance, latest_point, normalize_overview, safe_ratio, series_points, series_total,
)
from solaredge_mcp.timeframe import parse_api_timestamp

from . import fixtures as fx


def test_safe_ratio():
    assert safe_ratio(1, 4) == 0.25
    assert safe_ratio(1, 0) is None
    assert safe_ratio(None, 4) is None


def test_latest_point_skips_null():
    point = latest_point(fx.POWER)
    assert point[1] == pytest.approx(3723.5825)
    assert point[2] == fx.T3


def test_latest_point_prefers_requested_timestamp():
    at = parse_api_timestamp(fx.T2)
    assert latest_point(fx.METERS_GRID_ONLY["meters"]["64010276"]["importPower"], at)[1] == 50.0


def test_units_normalized():
    assert series_total({"unit": "KWH", "values": [{"timestamp": fx.T1, "value": 1.5}]}) == 1500.0
    assert series_points({"unit": "KW", "values": [{"timestamp": fx.T1, "value": 2}]})[0][1] == 2000.0


def test_percentage_fraction_is_scaled_to_percent():
    soe = fx.STORAGE["storage"]["7B05530B"]["stateOfEnergy"]
    assert latest_point(soe)[1] == pytest.approx(36.666662)
    # Values already on a 0..100 scale are kept.
    assert latest_point({"unit": "PERCENTAGE", "values": [{"timestamp": fx.T1, "value": 65.2}]})[1] == 65.2
    assert latest_point({"unit": "PERCENTAGE_100", "values": [{"timestamp": fx.T1, "value": 0.5}]})[1] == 0.5


def test_normalize_overview_handles_block_units():
    o = normalize_overview({"production": {"total": 6.4, "unit": "KWH", "toGrid": 0.1},
                            "consumption": {"total": 0.03, "unit": "MWH", "fromGrid": 0.0185}})
    assert o["pv_generation_wh"] == pytest.approx(6400)
    assert o["feed_in_wh"] == pytest.approx(100)
    assert o["consumption_wh"] == pytest.approx(30000)
    assert o["grid_import_wh"] == pytest.approx(18500)


def test_energy_balance_rates():
    b = energy_balance(fx.OVERVIEW)
    assert b["pv_generation"] == pytest.approx(6398.1294)
    assert b["battery_charged"] == pytest.approx(1836.8899)
    assert b["self_consumption_rate"] == pytest.approx((6398.1294 - 45.870003) / 6398.1294)
    assert b["self_sufficiency_rate"] == pytest.approx((30526.525 - 18501.39) / 30526.525)


def test_energy_balance_missing_blocks():
    b = energy_balance({})
    assert b["pv_generation"] is None and b["self_consumption_rate"] is None
