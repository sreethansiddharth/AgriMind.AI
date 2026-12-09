"""Sliding-window rate limiter.

In-memory implementation for a single process. For multiple API replicas, swap this
for a Redis-backed implementation with the same `hit` interface.
"""
import threading
import time
from collections import defaultdict, deque

from app.core.errors import AppError


class RateLimiter:
    def __init__(self):
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window_seconds: int) -> None:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - window_seconds:
                q.popleft()
            if len(q) >= limit:
                retry = int(window_seconds - (now - q[0])) + 1
                raise AppError(429, "rate_limited", "Too many attempts. Please wait and try again.", {"retry_after": retry})
            q.append(now)

    def exceeded(self, key: str, limit: int, window_seconds: int) -> bool:
        """Check without recording (used for counting failures only)."""
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - window_seconds:
                q.popleft()
            return len(q) >= limit

    def record(self, key: str) -> None:
        with self._lock:
            self._hits[key].append(time.monotonic())

    def clear(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def client_ip(request) -> str:
    # Behind a trusted proxy, configure uvicorn --proxy-headers so request.client reflects the real IP.
    return request.client.host if request.client else "unknown"
