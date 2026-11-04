# tests/test_errors.py
import pytest

from solaredge_mcp.errors import (
    SolarEdgeError, AuthError, ForbiddenError, NotFoundError,
    RateLimitError, ServerError, ValidationError, ConfigError,
    DailyLimitExceeded, CreditLimitError, map_http_status,
)


def test_base_error_carries_code_and_retriable():
    err = SolarEdgeError("boom", code="X", retriable=True, details={"a": 1})
    assert str(err) == "boom"
    assert err.code == "X"
    assert err.retriable is True
    assert err.details == {"a": 1}


def test_defaults():
    err = SolarEdgeError("boom")
    assert err.code == "SOLAREDGE_ERROR"
    assert err.retriable is False
    assert err.details == {}


@pytest.mark.parametrize("status,exc,retriable", [
    (400, ValidationError, False),
    (401, AuthError, False),
    (403, ForbiddenError, False),
    (404, NotFoundError, False),
    (429, RateLimitError, True),
    (500, ServerError, True),
    (503, ServerError, True),
])
def test_map_http_status(status, exc, retriable):
    err = map_http_status(status, "body text")
    assert isinstance(err, exc)
    assert err.retriable is retriable


def test_map_unknown_4xx_is_non_retriable_solaredge_error():
    err = map_http_status(418, "teapot")
    assert isinstance(err, SolarEdgeError)
    assert err.retriable is False


def test_problem_detail_is_extracted():
    err = map_http_status(400, '{"detail": "Failed to convert to Instant"}')
    assert "Instant" in str(err)
    assert err.details["detail"] == "Failed to convert to Instant"


def test_429_without_retry_after_and_remaining_quota_is_credit_limit():
    err = map_http_status(429, "", {"x-ratelimit-remaining-minute": "8"})
    assert isinstance(err, CreditLimitError)
    assert err.retriable is False


def test_401_hints_at_auth_command():
    assert "solaredge-mcp auth" in str(map_http_status(401, ""))
