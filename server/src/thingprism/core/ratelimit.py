"""How often something may be done: signing up, asking for a code, a wrong code or key, requests of an
application. Counted in memory: one process serves an installation (``core.lease``)."""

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

    def wait(self, key: str, *, limit: int | None = None) -> int:
        """Seconds until ``key`` may go again; 0 if it may go now."""
        cap = self.limit if limit is None else max(1, limit)
        with self._lock:
            hits = self._prune(key, time.monotonic())
            if len(hits) < cap:
                return 0
            return max(1, math.ceil(hits[-cap] + self.window - time.monotonic()))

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
