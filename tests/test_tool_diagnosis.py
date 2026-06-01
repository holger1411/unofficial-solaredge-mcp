# tests/test_tool_diagnosis.py
import datetime as dt

from solaredge_mcp.tools.diagnosis import diagnosis

NOW = dt.datetime(2026, 6, 1, 12, 0, 0)


class FakeClient:
    def __init__(self):
        self.network_calls = 0
        self.storage_called = False

    def get_inventory(self, site_id):
        self.network_calls += 1
        return {"Inventory": {"inverters": [
            {"name": "Inverter 1", "model": "SE16K",
             "serialNumber": "7F1-00", "cpuVersion": "2.52.311"},
        ]}}

    def get_overview(self, site_id):
        self.network_calls += 1
        return {"overview": {"lastUpdateTime": "2026-06-01 11:55:00"}}

    def get_storage_data(self, site_id, start_time, end_time):
        self.network_calls += 1
        self.storage_called = True
        return {"storageData": {"batteryCount": 1, "batteries": [{
            "serialNumber": "BAT-1", "nameplate": 10000, "modelNumber": "LG-1",
            "telemetries": [{"timeStamp": "2026-06-01 11:50:00", "batteryState": 3,
                             "stateOfCharge": 75, "fullPackEnergyAvailable": 9000}],
        }]}}


def test_health_check_skips_storage():
    client = FakeClient()
    data, calls = diagnosis(client, site_id=1, check_type="health", now=NOW)
    assert client.storage_called is False
    assert calls == 2
    assert data["inverters"][0]["serial_number"] == "7F1-00"
    assert data["battery"] is None
    assert data["data_freshness"]["is_fresh"] is True
    assert "recommendations" in data


def test_comprehensive_includes_battery_soh():
    client = FakeClient()
    data, calls = diagnosis(client, site_id=1, check_type="comprehensive", now=NOW)
    assert client.storage_called is True
    assert calls == 3
    assert data["battery"]["state_of_charge_pct"] == 75
    assert data["battery"]["soh"] == 0.9


def test_recommendations_can_be_disabled():
    client = FakeClient()
    data, _ = diagnosis(client, site_id=1, check_type="health",
                        include_recommendations=False, now=NOW)
    assert "recommendations" not in data


def test_stale_data_flagged():
    client = FakeClient()
    client.get_overview = lambda site_id: {"overview": {"lastUpdateTime": "2026-05-30 11:55:00"}}
    data, _ = diagnosis(client, site_id=1, check_type="health", now=NOW)
    assert data["data_freshness"]["is_fresh"] is False


def test_inverter_serial_from_live_SN_field():
    """Live API returns inverter serial as 'SN', not 'serialNumber'."""
    client = FakeClient()
    client.get_inventory = lambda site_id: {"Inventory": {"inverters": [
        {"name": "Inverter 1", "model": "SE10K", "cpuVersion": "4.24.22",
         "SN": "7B05530B-DE", "connectedOptimizers": 25},
    ]}}
    data, _ = diagnosis(client, site_id=1, check_type="health", now=NOW)
    assert data["inverters"][0]["serial_number"] == "7B05530B-DE"


def test_battery_soc_from_live_batteryPercentageState_field():
    """Live API returns battery SoC as 'batteryPercentageState', not 'stateOfCharge'."""
    client = FakeClient()
    client.get_storage_data = lambda site_id, start_time, end_time: {"storageData": {
        "batteryCount": 1, "batteries": [{
            "serialNumber": "BAT-1", "nameplate": 9200, "modelNumber": "SE-9.2",
            "telemetries": [{"timeStamp": "2026-06-01 11:50:00", "batteryState": 3,
                             "batteryPercentageState": 88, "fullPackEnergyAvailable": 9031}],
        }]}}
    data, _ = diagnosis(client, site_id=1, check_type="comprehensive", now=NOW)
    assert data["battery"]["state_of_charge_pct"] == 88
