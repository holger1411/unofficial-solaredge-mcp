# tests/fixtures.py
"""V2 payloads modelled on real responses (site 4265917, 2026-11-04)."""


def _series(unit, *pairs):
    return {"unit": unit, "values": [{"timestamp": t, "value": v} for t, v in pairs]}


T1, T2, T3, T4 = (
    "2026-11-04T10:00:00+01:00", "2026-11-04T10:15:00+01:00",
    "2026-11-04T10:30:00+01:00", "2026-11-04T10:45:00+01:00",
)

OVERVIEW = {
    "siteId": 4265917,
    "production": {"total": 6398.1294, "unit": "WH", "toSelfConsumption": 4515.37,
                   "toStorage": 1836.8899, "toGrid": 45.870003},
    "consumption": {"total": 30526.525, "unit": "WH", "fromPv": 4515.37,
                    "fromStorage": 7509.76, "fromGrid": 18501.39},
}

POWER = {
    "period": {"from": "2026-11-04T10:00:00+01:00", "to": "2026-11-04T11:00:00+01:00"},
    "unit": "W", "resolution": "QUARTER_HOUR",
    "values": [{"timestamp": T1, "value": 3000.0}, {"timestamp": T2, "value": 3500.0},
               {"timestamp": T3, "value": 3723.5825}, {"timestamp": T4, "value": None}],
}

METERS_GRID_ONLY = {
    "period": {}, "resolution": "QUARTER_HOUR",
    "meters": {"64010276": {
        "importEnergy": _series("WH", (T3, 0.0)),
        "importPower": _series("W", (T2, 50.0), (T3, 7.687246)),
        "exportEnergy": _series("WH", (T3, 2.0)),
        "exportPower": _series("W", (T2, 10.0), (T3, 3.049815)),
    }},
}

METERS_WITH_CONSUMPTION = {
    "period": {}, "resolution": "QUARTER_HOUR",
    "meters": {
        **METERS_GRID_ONLY["meters"],
        "CONSUMPTION": {
            "consumptionEnergy": _series("WH", (T3, 499.0)),
            "consumptionPower": _series("W", (T2, 1900.0), (T3, 2000.2594)),
        },
    },
}

STORAGE = {
    "period": {}, "resolution": "QUARTER_HOUR",
    "storage": {"7B05530B": {
        "chargePower": _series("W", (T2, 1500.0), (T3, 1762.3334)),
        "dischargePower": _series("W", (T2, 0.0), (T3, 0.0)),
        "chargeEnergy": _series("WH", (T3, 423.0)),
        "dischargeEnergy": _series("WH", (T3, 0.0)),
        "remainingEnergy": _series("WH", (T2, 2788.693), (T3, 3210.24)),
        "stateOfEnergy": _series("PERCENTAGE", (T2, 0.31851852), (T3, 0.36666662)),
        "acGridChargingEnergy": _series("WH", ("2026-11-04T10:58:29+01:00", 0.0)),
    }},
}

SITE = {
    "siteId": 4265917, "name": "Home", "peakPower": 9.9, "status": "ACTIVE",
    "installationDate": "2021-04-01T00:00:00+02:00",
    "lastUpdateTime": "2026-11-04T10:45:00+01:00",
    "location": {"country": "Germany", "timezone": "Europe/Berlin"},
}

ENERGY_YEARS = {
    "unit": "KWH", "resolution": "YEAR",
    "values": [{"timestamp": "2021-01-01T00:00:00+01:00", "value": 5000.0},
               {"timestamp": "2022-01-01T00:00:00+01:00", "value": 9000.5},
               {"timestamp": "2026-01-01T00:00:00+01:00", "value": None}],
}

DEVICES = [
    {"type": "INVERTER", "serialNumber": "7E1234B5-67", "manufacturer": "SolarEdge",
     "model": "SE10K-RWS", "firmwareVersion": "4.21.30", "active": True, "name": "Inverter 1",
     "connectedOptimizers": 24},
    {"type": "METER", "serialNumber": "64010276", "model": "SE-MTR", "active": True,
     "name": "Grid Meter", "meterType": "FeedIn", "form": "physical", "connectedTo": "7E1234B5-67"},
    {"type": "METER", "serialNumber": "CONSUMPTION", "active": True, "name": "Consumption",
     "meterType": "Consumption", "form": "virtual"},
    {"type": "BATTERY", "serialNumber": "7B05530B", "manufacturer": "SolarEdge",
     "model": "BAT-10K1P", "firmwareVersion": "2.1", "active": True, "name": "Battery 1"},
]

INVERTER_TELEMETRY = {"inverters": {"7E1234B5-67": {
    "power": _series("KW", ("2026-11-04T09:00:00+01:00", 3.1), ("2026-11-04T10:00:00+01:00", 3.6)),
}}}

STORAGE_HOURLY = {"storage": {"7B05530B": {
    "stateOfEnergy": _series("PERCENTAGE", ("2026-11-04T10:00:00+01:00", 0.36666662)),
    "remainingEnergy": _series("WH", ("2026-11-04T10:00:00+01:00", 3210.24)),
}}}
