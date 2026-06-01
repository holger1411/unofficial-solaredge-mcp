# src/solaredge_mcp/tools/base.py
"""Uniform result envelopes for tools."""

from __future__ import annotations

import datetime as dt
from typing import Any

TOOL_VERSION = "0.1.0"


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def success_envelope(tool: str, data: Any, api_calls: int) -> dict[str, Any]:
    return {
        "data": data,
        "_metadata": {
            "tool": tool,
            "version": TOOL_VERSION,
            "timestamp": _now_iso(),
            "api_calls": api_calls,
        },
    }


def error_envelope(tool: str, err: Exception) -> dict[str, Any]:
    return {
        "error": {
            "code": getattr(err, "code", "INTERNAL_ERROR"),
            "message": str(err),
            "retriable": getattr(err, "retriable", False),
            "details": getattr(err, "details", {}),
        },
        "_metadata": {
            "tool": tool,
            "version": TOOL_VERSION,
            "timestamp": _now_iso(),
        },
    }
