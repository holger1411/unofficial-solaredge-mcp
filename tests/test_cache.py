# tests/test_cache.py
from solaredge_mcp.cache import ResponseCache


def test_set_then_get_returns_value():
    clock = {"t": 1000.0}
    cache = ResponseCache(time_fn=lambda: clock["t"])
    cache.set("k", {"v": 1}, ttl=60)
    assert cache.get("k") == {"v": 1}


def test_expired_entry_returns_none():
    clock = {"t": 1000.0}
    cache = ResponseCache(time_fn=lambda: clock["t"])
    cache.set("k", {"v": 1}, ttl=60)
    clock["t"] = 1061.0  # past expiry
    assert cache.get("k") is None


def test_missing_key_returns_none():
    cache = ResponseCache()
    assert cache.get("absent") is None
