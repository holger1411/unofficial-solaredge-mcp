# tests/test_tool_live_status.py
from solaredge_mcp.tools.live_status import live_status


class FakeClient:
    def __init__(self):
        self.network_calls = 0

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


def test_live_status_maps_fields_and_counts_calls():
    data, calls = live_status(FakeClient(), site_id=1)
    assert calls == 2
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
