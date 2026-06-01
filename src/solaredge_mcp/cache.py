# src/solaredge_mcp/cache.py
"""A tiny thread-safe cache with per-entry TTLs."""

from __future__ import annotations

import threading
import time
from typing import Any, Callable


class ResponseCache:
    """In-memory cache; each entry has its own TTL (seconds)."""

    def __init__(self, time_fn: Callable[[], float] = time.monotonic) -> None:
        self._time_fn = time_fn
        self._data: dict[str, tuple[Any, float]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> Any | None:
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return None
            value, expiry = entry
            if self._time_fn() >= expiry:
                del self._data[key]
                return None
            return value

    def set(self, key: str, value: Any, ttl: float) -> None:
        with self._lock:
            self._data[key] = (value, self._time_fn() + ttl)
