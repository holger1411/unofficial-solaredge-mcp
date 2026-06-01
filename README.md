# SolarEdge MCP Server

A lean MCP server giving Claude access to a SolarEdge PV site via the
[SolarEdge Monitoring API](https://monitoringapi.solaredge.com).

## Tools

- **solaredge_live_status** — current power, energy flow (PV/battery/grid/load),
  battery charge, and today/month/lifetime production.
- **solaredge_energy_analysis** — production/consumption/self-consumption/feed-in/
  purchased over a period, plus self-consumption rate and self-sufficiency.
- **solaredge_diagnosis** — inverter status & firmware, data freshness, battery
  state of charge and State of Health.
- **solaredge_forecast** — heuristic production estimate from the historical
  daily average (no weather data).

## Configuration

Create a `.env` file (already git-ignored):

```
api_key = YOUR_SOLAREDGE_API_KEY
anlagen_id = YOUR_SITE_ID
```

`SOLAREDGE_API_KEY` / `SOLAREDGE_SITE_ID` are accepted as aliases.

## Install & run

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/solaredge-mcp        # runs over stdio
```

## Claude Desktop config

```json
{
  "mcpServers": {
    "solaredge": {
      "command": "/absolute/path/to/.venv/bin/solaredge-mcp"
    }
  }
}
```

## Notes & limits

- The SolarEdge API allows **300 requests/day** and 3 concurrent calls. Responses
  are cached (live data ~2 min, time series ~15 min, static data ~1 h) and a
  daily counter blocks further calls before hitting the API limit.
- Alerts are only available with an account-level API key, so `diagnosis` omits them.
- Times are interpreted in the site's local timezone by the API.

## Development

```bash
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest
```
