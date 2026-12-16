"""A rate limit for public endpoints (sign-up), counted in the database so that every API process of
an installation enforces the same limit: with several replicas a client gets ``limit`` tries in all,
not ``limit`` per replica."""

import math
import uuid
from datetime import datetime, timedelta

from sqlalchemy import Index, String, delete, select
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from .db import Base, utcnow
from .ids import uuid7


class RateLimitHit(Base):
    """One counted request (a sign-up, an emailed code) by a client. Kept for the limit's window."""

    __tablename__ = "rate_limit_hits"
    __table_args__ = (Index("ix_rate_limit_hits_bucket_subject_at", "bucket", "subject", "at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    bucket: Mapped[str] = mapped_column(String(40))
    """Which limit counted it (``register``, ``code``)."""
    subject: Mapped[str] = mapped_column(String(200))
    """Who was counted, e.g. the client's address."""
    at: Mapped[datetime]


class RateLimit:
    """At most ``limit`` hits per key within ``window_seconds``."""

    def __init__(
        self, factory: sessionmaker[Session], bucket: str, limit: int, window_seconds: float
    ) -> None:
        self._factory = factory
        self.bucket = bucket
        self.limit = limit
        self.window = timedelta(seconds=window_seconds)

    def wait(self, key: str) -> int:
        """Seconds until ``key`` may go again; 0 if it may go now."""
        now = utcnow()
        with self._factory() as session:
            recent = session.scalars(
                select(RateLimitHit.at)
                .where(
                    RateLimitHit.bucket == self.bucket,
                    RateLimitHit.subject == key[:200],
                    RateLimitHit.at > now - self.window,
                )
                .order_by(RateLimitHit.at.desc())
                .limit(self.limit)
            ).all()
        if len(recent) < self.limit:
            return 0
        # Free again once the oldest of the newest ``limit`` hits leaves the window.
        return max(1, math.ceil((recent[-1] + self.window - now).total_seconds()))

    def hit(self, key: str, session: Session | None = None) -> None:
        """Count a request. With ``session`` it is counted in that transaction (and rolled back with
        it); without, in its own, which commits at once."""
        if session is not None:
            self._hit(session, key)
            return
        with self._factory.begin() as own:
            self._hit(own, key)

    def reset(self) -> None:
        with self._factory.begin() as session:
            session.execute(delete(RateLimitHit).where(RateLimitHit.bucket == self.bucket))

    def _hit(self, session: Session, key: str) -> None:
        now = utcnow()
        session.add(RateLimitHit(bucket=self.bucket, subject=key[:200], at=now))
        session.execute(
            delete(RateLimitHit).where(
                RateLimitHit.bucket == self.bucket, RateLimitHit.at <= now - self.window
            )
        )
