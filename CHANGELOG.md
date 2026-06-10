# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-06-10

First stable release.

### Added

- Four MCP tools: `solaredge_live_status`, `solaredge_energy_analysis`,
  `solaredge_diagnosis`, and `solaredge_forecast` (heuristic, clearly labelled).
- True PV generation for sites with a DC-coupled battery (StorEdge):
  `pv_generation` / `pv_generation_today_wh` add the net energy stored in the
  battery to the inverter's AC production, matching the SolarEdge app/portal.
- Derived metrics: self-consumption rate, self-sufficiency (autarky), battery
  State of Health.
- Response caching by data volatility and a daily-request-budget guard for the
  SolarEdge API limit (300 requests/day).
- `solaredge-mcp` console script for easy MCP client configuration.
- CI (pytest on Python 3.10–3.13), SECURITY.md, CONTRIBUTING.md.

### Changed

- Configuration is read exclusively from `SOLAREDGE_`-prefixed environment
  variables (`SOLAREDGE_API_KEY`, `SOLAREDGE_SITE_ID`, `SOLAREDGE_BASE_URL`);
  the pre-release legacy aliases `api_key` and `anlagen_id` were removed.

### Security

- The API key is never written to logs, cache keys, or error messages;
  transport errors are reported by exception type only, since httpx error
  strings can contain the request URL (which carries the key).

[1.0.0]: https://github.com/holger1411/unofficial-solaredge-mcp/releases/tag/v1.0.0
