# Security Policy

## Supported versions

| Version | Supported |
|---------|-----------|
| 1.x     | yes       |
| < 1.0   | no        |

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Instead, use
[GitHub private vulnerability reporting](https://github.com/holger1411/unofficial-solaredge-mcp/security/advisories/new)
or email **office@holgerkoenemann.de**. You should receive a response within a
few days.

## Scope notes

- The server runs locally and speaks MCP over **stdio only**; it opens no
  network ports.
- The only secret it handles is the **SolarEdge API key**. It is read from the
  environment (or a local `.env` file), sent exclusively to the configured
  SolarEdge API endpoint, and deliberately kept out of logs, cache keys, and
  error messages. Reports about the key leaking through any of these paths are
  especially welcome.
- This is an unofficial community project; vulnerabilities in the SolarEdge
  Monitoring API itself should be reported to SolarEdge, not here.
