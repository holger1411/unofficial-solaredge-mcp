# tests/test_tool_live_status.py
import datetime as dt

from solaredge_mcp.tools.live_status import live_status

NOW = dt.datetime(2026, 6, 1, 12, 0, 0)


def _storage_net_200():
    powers = [0, 2000, 2000, 0, -2000, 0]  # net +200 Wh
    telemetries = [
        {"timeStamp": f"2026-06-01 11:{i*6:02d}:00", "power": p}
        for i, p in enumerate(powers)
    ]
    return {"batteries": [{"serialNumber": "B1", "telemetries": telemetries}]}


class FakeClient:
    def __init__(self):
        self.network_calls = 0
        self.storage_args = None

    def get_overview(self, site_id):
        self.network_calls += 1
        return {"overview": {
            "lastUpdateTime": "2026-06-01 11:50:00",
            "currentPower": {"power": 1500.0},
            "lastDayData": {"energy": 12000.0},
            "lastMonthData": {"energy": 350000.0},
            "lifeTimeData": {"energy": 5_000_000.0, "revenue": 1234.5},
        }}

    def get_current_power_flow(self, site_id):
        self.network_calls += 1
        return {"siteCurrentPowerFlow": {
            "unit": "W",
            "connections": [{"from": "PV", "to": "Load"}],
            "GRID": {"status": "Active", "currentPower": 0},
            "LOAD": {"status": "Active", "currentPower": 1500},
            "PV": {"status": "Active", "currentPower": 1500},
            "STORAGE": {"status": "Idle", "currentPower": 0,
                        "chargeLevel": 80, "critical": False},
        }}

    def get_storage_data_range(self, site_id, start_time, end_time):
        self.network_calls += 1
        self.storage_args = (site_id, start_time, end_time)
        return _storage_net_200()


def test_live_status_maps_fields_and_counts_calls():
    data, calls = live_status(FakeClient(), site_id=1, now=NOW)
    assert calls == 3  # overview + power flow + storageData
    assert data["current_power_w"] == 1500.0
    assert data["energy_today_wh"] == 12000.0
    assert data["energy_lifetime_wh"] == 5_000_000.0
    assert data["lifetime_revenue"] == 1234.5
    assert data["last_update_time"] == "2026-06-01 11:50:00"
    assert data["power_flow"]["unit"] == "W"
    assert data["power_flow"]["connections"] == [{"from": "PV", "to": "Load"}]
    assert data["battery"]["charge_level_pct"] == 80
    assert data["battery"]["status"] == "Idle"


def test_live_status_without_storage():
    client = FakeClient()
    client.get_current_power_flow = lambda site_id: {"siteCurrentPowerFlow": {
        "unit": "W", "connections": [], "GRID": {"status": "Active", "currentPower": 0},
        "LOAD": {"status": "Active", "currentPower": 0},
    }}
    data, _ = live_status(client, site_id=1)
    assert data["battery"] is None


def test_live_status_adds_pv_generation_today_from_battery():
    client = FakeClient()
    data, calls = live_status(client, site_id=1, now=NOW)
    assert data["energy_today_wh"] == 12000.0  # AC, unchanged
    assert data["pv_generation_today_wh"] == 12200.0  # + 200 Wh into battery
    # storage queried for today's window (midnight -> now)
    assert client.storage_args == (1, "2026-06-01 00:00:00", "2026-06-01 12:00:00")
    assert calls == 3
