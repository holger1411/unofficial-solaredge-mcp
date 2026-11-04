# src/solaredge_mcp/server.py
"""FastMCP server exposing four high-level SolarEdge tools."""

from __future__ import annotations

import argparse
import logging
import sys
from typing import Any

from mcp.server.fastmcp import FastMCP

from .client import SolarEdgeClient
from .config import get_settings
from .errors import SolarEdgeError
from .tools import base
from .tools.diagnosis import diagnosis as _diagnosis
from .tools.energy_analysis import energy_analysis as _energy_analysis
from .tools.forecast import forecast as _forecast
from .tools.live_status import live_status as _live_status

_INSTRUCTIONS = """\
Data comes from the SolarEdge Monitoring API V2 (free tier). There is no live
power flow: power values are 15-minute averages (`data_resolution:
QUARTER_HOUR`), so "current" means the latest complete quarter hour.

`pv_generation` / `pv_generation_today_wh` (= `energy_today_wh`) is the true PV
generation including energy that went straight into the battery; it matches
the SolarEdge app. Every API call costs one credit (free tier: 2,000/month);
responses are cached, so repeated questions within 15 minutes are free.
"""

mcp = FastMCP(name="solaredge-mcp-server", instructions=_INSTRUCTIONS)

_client: SolarEdgeClient | None = None


def get_client() -> SolarEdgeClient:
    """Build the SolarEdge client once, on first use."""
    global _client
    if _client is None:
        _client = SolarEdgeClient(get_settings())
    return _client


def _site_id() -> int:
    return get_settings().require_site_id()


@mcp.tool()
def solaredge_live_status() -> dict[str, Any]:
    """Latest 15-minute snapshot: PV power, power flow (PV/load/grid/battery in W),
    battery charge level, today's energy balance (Wh) and lifetime production.
    The V2 free tier has no live power flow, so values are 15-minute averages."""
    try:
        data, calls = _live_status(get_client(), _site_id())
        return base.success_envelope("solaredge_live_status", data, calls)
    except Exception as exc:  # noqa: BLE001 - surfaced as a structured envelope
        return base.error_envelope("solaredge_live_status", exc)


@mcp.tool()
def solaredge_energy_analysis(
    time_range: str = "1w",
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Energy balance (PV generation, consumption, self-consumption, feed-in, grid
    import, battery charge/discharge in Wh) and derived self-consumption rate and
    self-sufficiency (autarky) over a period. time_range: today|1d|1w|1m|3m|1y|custom.
    For 'custom' supply start_date and end_date as 'YYYY-MM-DD[ HH:MM:SS]' (site
    local time) or ISO-8601 with offset; maximum span 366 days. Costs one API credit."""
    try:
        data, calls = _energy_analysis(
            get_client(), _site_id(), time_range, start_date, end_date
        )
        return base.success_envelope("solaredge_energy_analysis", data, calls)
    except Exception as exc:  # noqa: BLE001
        return base.error_envelope("solaredge_energy_analysis", exc)


@mcp.tool()
def solaredge_diagnosis(
    check_type: str = "comprehensive",
    include_recommendations: bool = True,
) -> dict[str, Any]:
    """System health: site status, inverters/meters/batteries (firmware, active
    flag, latest hourly telemetry), data freshness; 'performance' adds today's
    specific yield; 'comprehensive' adds battery state of energy and estimated
    usable capacity (State of Health is not available in API V2).
    check_type: health|performance|comprehensive."""
    try:
        data, calls = _diagnosis(
            get_client(), _site_id(), check_type, include_recommendations
        )
        return base.success_envelope("solaredge_diagnosis", data, calls)
    except Exception as exc:  # noqa: BLE001
        return base.error_envelope("solaredge_diagnosis", exc)


@mcp.tool()
def solaredge_forecast(
    forecast_type: str = "daily",
    lookback_days: int = 14,
) -> dict[str, Any]:
    """Heuristic production estimate from the historical daily average of complete
    days (no weather data). forecast_type: daily|weekly; lookback_days 1-365."""
    try:
        data, calls = _forecast(get_client(), _site_id(), forecast_type, lookback_days)
        return base.success_envelope("solaredge_forecast", data, calls)
    except Exception as exc:  # noqa: BLE001
        return base.error_envelope("solaredge_forecast", exc)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="solaredge-mcp",
        description="Unofficial SolarEdge MCP server (Monitoring API V2). "
        "Without a subcommand it serves MCP over stdio.",
    )
    sub = parser.add_subparsers(dest="command")
    auth = sub.add_parser("auth", help="Grant access via SolarEdge OAuth (one-time consent).")
    auth.add_argument(
        "--no-browser", action="store_true", help="Print the consent URL instead of opening it."
    )
    sub.add_parser("serve", help="Run the MCP server over stdio (default).")
    return parser


def main(argv: list[str] | None = None) -> None:
    """Entry point: `solaredge-mcp` (stdio server) or `solaredge-mcp auth`."""
    args = _build_parser().parse_args(argv)
    # httpx logs request lines at INFO; keep it quiet. Tokens are only ever sent
    # in the Authorization header, never in URLs.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if args.command == "auth":
        from .auth import run_auth

        try:
            settings = get_settings()
            code = run_auth(settings, open_browser=not args.no_browser)
        except SolarEdgeError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            code = 1
        except KeyboardInterrupt:
            code = 130
        raise SystemExit(code)

    mcp.run()


if __name__ == "__main__":
    main()
