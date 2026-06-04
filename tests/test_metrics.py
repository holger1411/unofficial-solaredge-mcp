# tests/test_metrics.py
from solaredge_mcp.metrics import (
    safe_ratio, sum_meter_values, energy_summary, battery_soh, battery_energy,
)


def _battery(*powers, grid_charging=None):
    """Build a storageData dict with one battery, telemetries 6 min (0.1h) apart."""
    telemetries = []
    for i, p in enumerate(powers):
        minute = i * 6
        tel = {"timeStamp": f"2026-06-04 12:{minute:02d}:00", "power": p}
        if grid_charging is not None:
            tel["ACGridCharging"] = grid_charging[i]
        telemetries.append(tel)
    return {"batteries": [{"serialNumber": "B1", "telemetries": telemetries}]}


def test_battery_energy_integrates_charge_and_discharge():
    # 0→2000→2000→0 (charge), then 0→-2000→0 (discharge); intervals are 0.1h.
    storage = _battery(0, 2000, 2000, 0, -2000, 0)
    result = battery_energy(storage)
    assert result["charged_wh"] == 400
    assert result["discharged_wh"] == 200
    assert result["net_stored_wh"] == 200


def test_battery_energy_none_without_batteries():
    assert battery_energy({"batteries": []}) is None
    assert battery_energy({}) is None


def test_battery_energy_flags_ac_grid_charging():
    no_grid = battery_energy(_battery(0, 1000, 0))
    assert no_grid["ac_grid_charging"] is False
    with_grid = battery_energy(_battery(0, 1000, 0, grid_charging=[0, 500, 0]))
    assert with_grid["ac_grid_charging"] is True


def test_safe_ratio_normal():
    assert safe_ratio(1, 4) == 0.25


def test_safe_ratio_zero_denominator_is_none():
    assert safe_ratio(5, 0) is None
    assert safe_ratio(5, None) is None


def test_sum_meter_values_skips_nulls():
    meter = {"values": [{"value": 10}, {"value": None}, {"value": 5}, {}]}
    assert sum_meter_values(meter) == 15


def test_energy_summary_full():
    details = {
        "unit": "Wh",
        "meters": [
            {"type": "Production", "values": [{"value": 1000}]},
            {"type": "Consumption", "values": [{"value": 800}]},
            {"type": "SelfConsumption", "values": [{"value": 600}]},
            {"type": "FeedIn", "values": [{"value": 400}]},
            {"type": "Purchased", "values": [{"value": 200}]},
        ],
    }
    summary = energy_summary(details)
    assert summary["production"] == 1000
    assert summary["consumption"] == 800
    assert summary["self_consumption_rate"] == 0.6
    assert summary["self_sufficiency_rate"] == 0.75
    assert summary["unit"] == "Wh"


def test_energy_summary_production_only():
    details = {"unit": "Wh", "meters": [
        {"type": "Production", "values": [{"value": 1000}]},
    ]}
    summary = energy_summary(details)
    assert summary["production"] == 1000
    assert summary["consumption"] is None
    assert summary["self_consumption_rate"] is None
    assert summary["self_sufficiency_rate"] is None


def test_battery_soh():
    assert battery_soh(nameplate=10000, full_pack_energy_available=9000) == 0.9
    assert battery_soh(nameplate=0, full_pack_energy_available=9000) is None
    assert battery_soh(nameplate=None, full_pack_energy_available=9000) is None
