# src/solaredge_mcp/errors.py
"""Error types and HTTP-status mapping for the SolarEdge client."""

from __future__ import annotations

import json
from typing import Any, Mapping


class SolarEdgeError(Exception):
    """Base error carrying a stable code, retriability and structured details."""

    def __init__(
        self,
        message: str,
        code: str = "SOLAREDGE_ERROR",
        retriable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retriable = retriable
        self.details = details or {}


class ConfigError(SolarEdgeError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="CONFIG_ERROR", retriable=False, details=details)


class ValidationError(SolarEdgeError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="VALIDATION_ERROR", retriable=False, details=details)


class AuthError(SolarEdgeError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="AUTH_ERROR", retriable=False, details=details)


class ForbiddenError(SolarEdgeError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="FORBIDDEN_OR_LIMIT", retriable=False, details=details)


class NotFoundError(SolarEdgeError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="NOT_FOUND", retriable=False, details=details)


class RateLimitError(SolarEdgeError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="RATE_LIMITED", retriable=True, details=details)


class ServerError(SolarEdgeError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="SERVER_ERROR", retriable=True, details=details)


class DailyLimitExceeded(SolarEdgeError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="DAILY_LIMIT_EXCEEDED", retriable=False, details=details)


class CreditLimitError(SolarEdgeError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="CREDIT_LIMIT_EXCEEDED", retriable=False, details=details)


def _problem_detail(body: str) -> str:
    """Extract the RFC 7807 ``detail`` (or a short body snippet) from an error body."""
    try:
        data = json.loads(body or "")
    except ValueError:
        data = None
    if isinstance(data, dict):
        for key in ("detail", "message", "title"):
            if data.get(key):
                return str(data[key])[:300]
    return (body or "")[:200]


def map_http_status(
    status: int, body: str, headers: Mapping[str, str] | None = None
) -> SolarEdgeError:
    """Translate an HTTP error status into a typed SolarEdgeError."""
    headers = headers or {}
    detail = _problem_detail(body)
    info: dict[str, Any] = {"status": status, "detail": detail}
    if status == 400:
        return ValidationError(f"SolarEdge rejected the request: {detail}", info)
    if status == 401:
        return AuthError(
            "Authentication failed (access token rejected). Run `solaredge-mcp auth` "
            "if this persists.",
            info,
        )
    if status == 403:
        return ForbiddenError(
            "Forbidden: no access to this site, missing scope (SITE_DATA/DEVICE_DATA) "
            "or the feature is not part of your API tier.",
            info,
        )
    if status == 404:
        return NotFoundError("Resource not found.", info)
    if status == 410:
        return SolarEdgeError("Endpoint retired (HTTP 410).", code="GONE", details=info)
    if status == 429:
        remaining = (headers.get("x-ratelimit-remaining-minute") or "").strip()
        retry_after = headers.get("retry-after")
        if remaining not in ("", "0") and not retry_after:
            return CreditLimitError(
                "Monthly SolarEdge API credit limit reached; it resets with the "
                "billing cycle.",
                info,
            )
        if retry_after:
            info["retry_after"] = retry_after
        return RateLimitError("Too many requests to the SolarEdge API (per-minute limit).", info)
    if status >= 500:
        return ServerError(f"SolarEdge server error ({status}).", info)
    return SolarEdgeError(f"Unexpected API error ({status}).", details=info)
