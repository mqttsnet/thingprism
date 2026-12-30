"""Rate limits for public and security-sensitive endpoints.

``RateLimit`` counts in memory for a single process. ``SharedRateLimit`` stores hits in
``rate_limit_hits`` when ``shared=True`` (PostgreSQL team mode with several replicas), so limits
hold across every replica; with ``shared=False`` (SQLite) it behaves identically to ``RateLimit``.
"""

import math
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timedelta

from sqlalchemy import Index, String, delete, select
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from .db import Base, utcnow
from .ids import uuid7


class RateLimitHit(Base):
    """One counted request in a shared rate-limit bucket."""

    __tablename__ = "rate_limit_hits"
    __table_args__ = (Index("ix_rate_limit_hits_bucket_key_at", "bucket", "key", "at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    bucket: Mapped[str] = mapped_column(String(48))
    key: Mapped[str] = mapped_column(String(200))
    at: Mapped[datetime]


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


class SharedRateLimit(RateLimit):
    """Rate limit backed by ``rate_limit_hits`` across replicas when ``shared=True``."""

    def __init__(
        self,
        limit: int,
        window_seconds: float,
        *,
        bucket: str,
        factory: sessionmaker[Session],
        shared: bool,
    ) -> None:
        super().__init__(limit, window_seconds)
        self.bucket = bucket[:48]
        self._factory = factory
        self.shared = shared

    def wait(self, key: str, *, limit: int | None = None) -> int:
        if not self.shared:
            return super().wait(key, limit=limit)
        cap = self.limit if limit is None else max(1, limit)
        now = utcnow()
        cutoff = now - timedelta(seconds=self.window)
        trimmed = key[:200]
        with self._factory() as session:
            hits = list(
                session.scalars(
                    select(RateLimitHit.at)
                    .where(
                        RateLimitHit.bucket == self.bucket,
                        RateLimitHit.key == trimmed,
                        RateLimitHit.at > cutoff,
                    )
                    .order_by(RateLimitHit.at.desc())
                    .limit(cap)
                )
            )
        if len(hits) < cap:
            return 0
        until = hits[-1] + timedelta(seconds=self.window)
        return max(1, math.ceil((until - now).total_seconds()))

    def hit(self, key: str) -> None:
        if not self.shared:
            super().hit(key)
            return
        now = utcnow()
        cutoff = now - timedelta(seconds=self.window)
        trimmed = key[:200]
        with self._factory.begin() as session:
            session.execute(
                delete(RateLimitHit).where(
                    RateLimitHit.bucket == self.bucket,
                    RateLimitHit.key == trimmed,
                    RateLimitHit.at <= cutoff,
                )
            )
            session.add(RateLimitHit(bucket=self.bucket, key=trimmed, at=now))

    def reset(self) -> None:
        super().reset()
        if not self.shared:
            return
        with self._factory.begin() as session:
            session.execute(delete(RateLimitHit).where(RateLimitHit.bucket == self.bucket))
