# src/solaredge_mcp/errors.py
"""Error types and HTTP-status mapping for the SolarEdge client."""

from __future__ import annotations

from typing import Any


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


def map_http_status(status: int, body: str) -> SolarEdgeError:
    """Translate an HTTP error status into a typed SolarEdgeError."""
    snippet = (body or "")[:200]
    if status == 401:
        return AuthError("Authentication failed. Check your API key.", {"body": snippet})
    if status == 403:
        return ForbiddenError(
            "Forbidden: usage limit or no permission for this site.", {"body": snippet}
        )
    if status == 404:
        return NotFoundError("Resource not found.", {"body": snippet})
    if status == 429:
        return RateLimitError("Too many requests to the SolarEdge API.", {"body": snippet})
    if status >= 500:
        return ServerError(f"SolarEdge server error ({status}).", {"body": snippet})
    return SolarEdgeError(f"Unexpected API error ({status}).", details={"body": snippet})
