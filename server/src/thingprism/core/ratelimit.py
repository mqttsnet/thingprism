"""A small in-process rate limit for public endpoints (sign-up). Each API process keeps its own
counts, so with several replicas the limit applies per replica."""

import math
import threading
import time
from collections import deque


class RateLimit:
    def __init__(self, limit: int, window_seconds: float) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def wait(self, key: str) -> int:
        """Seconds until ``key`` may go again; 0 if it may go now."""
        with self._lock:
            hits = self._prune(key, time.monotonic())
            if len(hits) < self.limit:
                return 0
            return max(1, math.ceil(hits[0] + self.window - time.monotonic()))

    def hit(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            self._prune(key, now).append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def _prune(self, key: str, now: float) -> deque[float]:
        hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        if not hits and len(self._hits) > 10_000:
            self._hits = {k: v for k, v in self._hits.items() if v}
            self._hits[key] = hits
        return hits
