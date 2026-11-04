# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.0.0] - 2026-11-04

Port to the SolarEdge **Monitoring API V2**. The V1 API (API key) was retired on
2026-11-03 and now answers HTTP 410.

### Breaking

- Authentication is **OAuth 2.0 Site Access only**. `SOLAREDGE_API_KEY` was
  removed; setting only the old key yields a clear configuration error that
  explains the V1 retirement. New required settings: `SOLAREDGE_CLIENT_ID`,
  `SOLAREDGE_CLIENT_SECRET` (plus `SOLAREDGE_SITE_ID`).
- Default `SOLAREDGE_BASE_URL` is now `https://monitoringapi.solaredge.com/v2`.
- `solaredge_live_status` reports **15-minute averages** (`data_resolution:
  "QUARTER_HOUR"`) with a new, fixed set of keys (W / Wh); the V2 free tier has
  no live power flow. Month-to-date energy was dropped.
- `solaredge_energy_analysis`: the `meters` parameter was removed (data comes
  from `/overview`).
- `solaredge_diagnosis`: battery State of Health, alerts and V1 equipment
  details (temperature, voltages) are no longer available and are reported as
  such.
- The 300 requests/day guard was replaced by a configurable daily credit budget
  (`SOLAREDGE_DAILY_REQUEST_LIMIT`, default 60/day ≈ 1,800 of 2,000 monthly credits).

### Added

- `solaredge-mcp auth [--no-browser]`: local consent flow (listener on
  `SOLAREDGE_REDIRECT_URI`, state validation, code exchange, refresh-token
  storage, prints the granted site ID). `solaredge-mcp` / `solaredge-mcp serve`
  starts the stdio server as before.
- Token store: OS keychain (`keyring>=25`; native `security` tool on macOS,
  bare token string, configurable service/account) with automatic fallback to a
  `0600` JSON file; `SOLAREDGE_TOKEN_STORE=file` forces the file.
- OAuth client: thread-safe in-memory access-token cache, refresh 60 s before
  expiry, immediate persistence of the rotated refresh token, re-read of the
  store before refreshing and on `invalid_grant`, one forced refresh + retry on
  HTTP 401.
- Lifetime energy from `/energy` YEAR buckets since installation (cached 6 h).
- HTTP 410 / credit-limit (429) error mapping.

### Changed

- Time windows are sent as ISO-8601 UTC instants (`…Z`); caching TTLs: live
  15 min, time series 1 h, static 6 h.
- Dependency pinned to `mcp>=1.27,<2`: the MCP Python SDK 2.x renamed
  `FastMCP` and broke fresh installs.

### Security

- Client secret, access and refresh tokens never appear in logs, URLs, cache
  keys, error messages or CLI output; the `auth` command opens a local port only
  for the duration of the consent.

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

[2.0.0]: https://github.com/holger1411/unofficial-solaredge-mcp/releases/tag/v2.0.0
[1.0.0]: https://github.com/holger1411/unofficial-solaredge-mcp/releases/tag/v1.0.0
