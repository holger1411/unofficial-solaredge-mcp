# Security Policy

## Supported versions

| Version | Supported |
|---------|-----------|
| 2.x     | yes       |
| 1.x     | no (V1 API retired 2026-11-03) |
| < 1.0   | no        |

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Instead, use
[GitHub private vulnerability reporting](https://github.com/holger1411/unofficial-solaredge-mcp/security/advisories/new)
or email **office@holgerkoenemann.de**. You should receive a response within a
few days.

## Scope notes

- The server runs locally and speaks MCP over **stdio only**; it opens no
  network ports. Only `solaredge-mcp auth` briefly listens on the host/port of
  `SOLAREDGE_REDIRECT_URI` (default `localhost`) during the OAuth consent; it
  validates the `state` parameter and stops after the callback or 10 minutes.
- Secrets handled: the **OAuth client secret** (from the environment / `.env`),
  the **refresh token** (OS keychain, or a `0600` file) and the short-lived
  **access token** (memory only). They are sent exclusively to the configured
  SolarEdge token/API endpoints and deliberately kept out of logs, URLs, cache
  keys, error messages and CLI output. Reports about any of them leaking
  through these paths are especially welcome.
- This is an unofficial community project; vulnerabilities in the SolarEdge
  Monitoring API itself should be reported to SolarEdge, not here.
