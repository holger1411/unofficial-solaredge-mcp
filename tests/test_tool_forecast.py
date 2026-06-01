# tests/test_tool_forecast.py
import datetime as dt

from solaredge_mcp.tools.forecast import forecast

NOW = dt.datetime(2026, 6, 1, 12, 0, 0)


class FakeClient:
    def __init__(self):
        self.network_calls = 0
        self.last_args = None

    def get_energy(self, site_id, start_date, end_date, time_unit="DAY"):
        self.network_calls += 1
        self.last_args = (site_id, start_date, end_date, time_unit)
        return {"energy": {"unit": "Wh", "values": [
            {"date": "2026-05-30 00:00:00", "value": 10000.0},
            {"date": "2026-05-31 00:00:00", "value": None},
            {"date": "2026-06-01 00:00:00", "value": 20000.0},
        ]}}


def test_daily_forecast_uses_average():
    client = FakeClient()
    data, calls = forecast(client, site_id=1, forecast_type="daily",
                           lookback_days=14, now=NOW)
    assert calls == 1
    assert data["method"] == "historical_average"
    assert data["days_with_data"] == 2
    assert data["avg_daily_production_wh"] == 15000.0
    assert data["estimated_production_wh"] == 15000.0
    assert client.last_args[3] == "DAY"


def test_weekly_forecast_multiplies_by_seven():
    client = FakeClient()
    data, _ = forecast(client, site_id=1, forecast_type="weekly",
                       lookback_days=14, now=NOW)
    assert data["estimated_production_wh"] == 105000.0


def test_no_data_yields_none_estimate():
    client = FakeClient()
    client.get_energy = lambda *a, **k: {"energy": {"unit": "Wh", "values": []}}
    data, _ = forecast(client, site_id=1, forecast_type="daily", now=NOW)
    assert data["avg_daily_production_wh"] is None
    assert data["estimated_production_wh"] is None
