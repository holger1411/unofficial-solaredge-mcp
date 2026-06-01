# tests/test_base.py
from solaredge_mcp.tools.base import success_envelope, error_envelope, TOOL_VERSION
from solaredge_mcp.errors import RateLimitError


def test_success_envelope_shape():
    env = success_envelope("my_tool", {"x": 1}, api_calls=2)
    assert env["data"] == {"x": 1}
    assert env["_metadata"]["tool"] == "my_tool"
    assert env["_metadata"]["version"] == TOOL_VERSION
    assert env["_metadata"]["api_calls"] == 2
    assert "timestamp" in env["_metadata"]
    assert "error" not in env


def test_error_envelope_from_solaredge_error():
    env = error_envelope("my_tool", RateLimitError("too many"))
    assert env["error"]["code"] == "RATE_LIMITED"
    assert env["error"]["retriable"] is True
    assert env["error"]["message"] == "too many"
    assert "data" not in env


def test_error_envelope_from_generic_exception():
    env = error_envelope("my_tool", ValueError("boom"))
    assert env["error"]["code"] == "INTERNAL_ERROR"
    assert env["error"]["retriable"] is False
    assert env["error"]["message"] == "boom"
