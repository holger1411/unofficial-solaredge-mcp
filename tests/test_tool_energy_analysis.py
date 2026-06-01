# tests/test_tool_energy_analysis.py
import datetime as dt

from solaredge_mcp.tools.energy_analysis import energy_analysis

NOW = dt.datetime(2026, 6, 1, 12, 0, 0)


class FakeClient:
    def __init__(self):
        self.network_calls = 0
        self.last_args = None

    def get_energy_details(self, site_id, start_time, end_time, time_unit, meters=None):
        self.network_calls += 1
        self.last_args = (site_id, start_time, end_time, time_unit, meters)
        return {"energyDetails": {
            "unit": "Wh",
            "timeUnit": time_unit,
            "meters": [
                {"type": "Production", "values": [{"value": 1000}]},
                {"type": "Consumption", "values": [{"value": 800}]},
                {"type": "SelfConsumption", "values": [{"value": 600}]},
            ],
        }}


def test_energy_analysis_builds_summary_and_passes_window():
    client = FakeClient()
    data, calls = energy_analysis(client, site_id=1, time_range="1w", now=NOW)
    assert calls == 1
    assert data["time_range"] == "1w"
    assert data["time_unit"] == "HOUR"
    assert client.last_args[0] == 1
    assert client.last_args[3] == "HOUR"
    assert data["summary"]["production"] == 1000
    assert data["summary"]["self_consumption_rate"] == 0.6


def test_energy_analysis_forwards_meters_filter():
    client = FakeClient()
    energy_analysis(client, site_id=1, time_range="today", now=NOW, meters="PRODUCTION")
    assert client.last_args[4] == "PRODUCTION"


def test_energy_analysis_custom_range_passes_through():
    client = FakeClient()
    data, _ = energy_analysis(
        client, site_id=1, time_range="custom",
        start_date="2026-05-01 00:00:00", end_date="2026-05-10 00:00:00", now=NOW,
    )
    assert client.last_args[1] == "2026-05-01 00:00:00"
    assert client.last_args[2] == "2026-05-10 00:00:00"
    assert data["time_range"] == "custom"
