# src/solaredge_mcp/server.py
"""FastMCP server exposing four high-level SolarEdge tools."""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from .client import SolarEdgeClient
from .config import get_settings
from .tools import base
from .tools.diagnosis import diagnosis as _diagnosis
from .tools.energy_analysis import energy_analysis as _energy_analysis
from .tools.forecast import forecast as _forecast
from .tools.live_status import live_status as _live_status

_INSTRUCTIONS = """\
SolarEdge sites with a DC-coupled battery (StorEdge) report two different
"production" numbers, and the distinction matters for "how much did the system
produce?":

- `ac_production` / `energy_today_wh` come from the inverter's AC production
  meter. PV energy that charges the battery over the DC bus never crosses this
  meter, so on sunny days with a charging battery this UNDER-reports PV.
- `pv_generation` / `pv_generation_today_wh` add the net energy stored in the
  battery back in (from storageData) and match the figure shown in the
  SolarEdge mobile app / HEMS portal.

For "how much PV did the system generate?" prefer `pv_generation`. Use
`ac_production` only for AC-side energy-balance math (production =
self_consumption + feed_in). When `ac_grid_charging` is true the battery was
charged from the grid (not PV), so `pv_generation` may be slightly overstated.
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
    return get_settings().site_id


@mcp.tool()
def solaredge_live_status() -> dict[str, Any]:
    """Current power, energy flow (PV/battery/grid/load), battery charge level,
    and today/this-month/lifetime production for the configured site.
    `energy_today_wh` is AC production; `pv_generation_today_wh` adds the energy
    stored in the DC-coupled battery and matches the SolarEdge app/HEMS."""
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
    meters: str | None = None,
) -> dict[str, Any]:
    """Energy balance and derived metrics (self-consumption rate, self-sufficiency)
    over a period. time_range: today|1d|1w|1m|3m|1y|custom. For 'custom' supply
    start_date and end_date as 'YYYY-MM-DD HH:MM:SS'. meters: optional comma list
    (Production,Consumption,SelfConsumption,FeedIn,Purchased). The summary reports
    both `ac_production` (inverter AC meter) and `pv_generation` (= AC + net
    battery storage), the latter matching the SolarEdge app/HEMS for DC-coupled
    batteries."""
    try:
        data, calls = _energy_analysis(
            get_client(), _site_id(), time_range, start_date, end_date, meters
        )
        return base.success_envelope("solaredge_energy_analysis", data, calls)
    except Exception as exc:  # noqa: BLE001
        return base.error_envelope("solaredge_energy_analysis", exc)


@mcp.tool()
def solaredge_diagnosis(
    check_type: str = "comprehensive",
    include_recommendations: bool = True,
) -> dict[str, Any]:
    """System health: inverter status/firmware, data freshness, and (for
    check_type='comprehensive') battery state of charge and State of Health.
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
    """Heuristic production estimate from the historical daily average (no
    weather data). forecast_type: daily|weekly."""
    try:
        data, calls = _forecast(get_client(), _site_id(), forecast_type, lookback_days)
        return base.success_envelope("solaredge_forecast", data, calls)
    except Exception as exc:  # noqa: BLE001
        return base.error_envelope("solaredge_forecast", exc)


def main() -> None:
    """Entry point: run the server over stdio."""
    # httpx logs each request URL at INFO, which would expose the api_key query
    # parameter in stderr. Keep its logger at WARNING so the key is never logged.
    import logging

    logging.getLogger("httpx").setLevel(logging.WARNING)
    mcp.run()


if __name__ == "__main__":
    main()
