"""The scheduler lease: background work that must run once for the whole installation runs in one
process at a time.

One process serves an installation: who waits for the answer of a computer (``devices.service.ask``), the
screens of windows (``devices.lines``), what the gateway is answering and how often an application has asked
are in its memory. But on PostgreSQL two are there for a moment, when an upgrade starts the new container
before the old one is gone, or when somebody starts a second one by mistake. The loops that would do the
same work twice then (quota and proxy monitors, usage sweepers, mail, notifications forwarding, backups,
update checks, and this server's embedded runner) run only in the process holding the lease ``scheduler``
in ``server_leases``. The holder renews it every sixth of its length; another process takes it over once it
has run out (the holder crashed, froze or lost the database), or at once when the holder gives it up on
shutdown. A holder that cannot renew stops its loops before the lease runs out, so two processes never run
them together. A second one that stays is said in its log.

Personal mode (SQLite) is one process: it leads from start to stop without the table.
"""

import logging
import math
import os
import socket
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import String, case, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker

from .db import Base, utcnow
from .ids import uuid7

log = logging.getLogger("thingprism.lease")

SCHEDULER = "scheduler"


class ServerLease(Base):
    """Which process does a piece of work that one process does for the whole installation, until when."""

    __tablename__ = "server_leases"

    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    holder: Mapped[str | None] = mapped_column(String(200))
    """``<host>:<pid>:<random>`` of the process holding it; None once given up."""
    acquired_at: Mapped[datetime | None]
    expires_at: Mapped[datetime]


def claim(session: Session, name: str, holder: str, *, ttl: timedelta, now: datetime) -> bool:
    """Renew the lease if ``holder`` has it, or take it if nobody has it any more. True when
    ``holder`` holds it until ``now + ttl``."""
    lease = ServerLease
    taken = session.execute(
        update(lease)
        .where(
            lease.name == name,
            or_(lease.holder == holder, lease.holder.is_(None), lease.expires_at <= now),
        )
        .values(
            holder=holder,
            expires_at=now + ttl,
            acquired_at=case((lease.holder == holder, lease.acquired_at), else_=now),
        )
        .execution_options(synchronize_session=False)
    )
    if taken.rowcount == 1:  # type: ignore[attr-defined]
        return True
    if session.scalar(select(lease.name).where(lease.name == name)) is not None:
        return False
    try:
        with session.begin_nested():
            session.add(ServerLease(name=name, holder=holder, acquired_at=now, expires_at=now + ttl))
    except IntegrityError:
        return False  # another process made it a moment ago
    return True


def release(session: Session, name: str, holder: str, now: datetime) -> None:
    """Give the lease up, so another process takes it over at its next look."""
    session.execute(
        update(ServerLease)
        .where(ServerLease.name == name, ServerLease.holder == holder)
        .values(holder=None, expires_at=now)
        .execution_options(synchronize_session=False)
    )


class Leadership:
    """Runs ``lead`` while this process holds the lease ``name``.

    ``lead`` starts the work and returns the function that stops it. ``shared=False`` (SQLite, one
    process) leads from ``start`` to ``stop`` and never touches the table.
    """

    def __init__(
        self,
        factory: sessionmaker[Session],
        lead: Callable[[], Callable[[], None]],
        *,
        shared: bool,
        name: str = SCHEDULER,
        ttl: float = 30.0,
    ) -> None:
        self._factory = factory
        self._lead = lead
        self.shared = shared
        self.name = name
        self.ttl = timedelta(seconds=ttl)
        self.every = ttl / 6
        """Seconds between renewals (and, for a process waiting, between looks)."""
        self.holder = f"{socket.gethostname()[:120]}:{os.getpid()}:{uuid7().hex[-8:]}"
        self._end: Callable[[], None] | None = None
        self._valid_until = 0.0
        self._failing = False
        self._waits_since: float | None = None
        """When another process was first found to hold it. ``inf``: that was said."""
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"lease-{name}", daemon=True)

    @property
    def leading(self) -> bool:
        return self._end is not None

    def start(self) -> None:
        """Lead now if the lease is free (always, unshared), then keep looking in the background."""
        if not self.shared:
            with self._lock:
                self._begin()
            return
        self.beat()
        self._thread.start()

    def stop(self) -> None:
        """Stop the work and give the lease up (shutdown)."""
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=self.every + 10)
        locked = self._lock.acquire(timeout=10)
        try:
            led = self._finish()
        finally:
            if locked:
                self._lock.release()
        if not (led and self.shared):
            return
        try:
            with self._factory.begin() as session:
                release(session, self.name, self.holder, utcnow())
        except Exception:
            log.warning(
                "Could not give up the %s lease; another process takes it over when it runs out", self.name
            )
            return
        log.info("Gave up the %s lease (%s)", self.name, self.holder)

    def beat(self) -> None:
        """Renew or take the lease once, and start or stop the work to match."""
        with self._lock:
            if self._stop.is_set():
                return
            asked = time.monotonic()
            try:
                held = self._claim()
            except Exception as exc:
                if not self._failing:
                    log.warning("Could not renew the %s lease: %s", self.name, exc)
                self._failing = True
                if self.leading and time.monotonic() >= self._valid_until:
                    log.warning(
                        "The %s lease runs out before it can be renewed: stopping the work it covers",
                        self.name,
                    )
                    self._finish()
                return
            if self._failing:
                log.info("The %s lease can be renewed again", self.name)
                self._failing = False
            if held:
                # Looking only every ``every`` seconds, stop at least that long before the lease
                # runs out, in case the clocks of the processes differ.
                self._valid_until = asked + self.ttl.total_seconds() - 2 * self.every
                self._waits_since = None
                if not self.leading:
                    self._begin()
                return
            if self.leading:
                log.warning("Another process took the %s lease over: stopping the work it covers", self.name)
                self._finish()
            self._not_alone(asked)

    def _not_alone(self, now: float) -> None:
        """An upgrade is over after a moment, and what a crashed process held runs out."""
        if self._waits_since is None:
            self._waits_since = now
        elif now - self._waits_since > 2 * self.ttl.total_seconds():
            self._waits_since = math.inf
            log.error(
                "Another ThingPrism server is running on this database. Only one can: a computer, a window "
                "or an application that reaches the other one gets no answer. Stop one of them."
            )

    def _claim(self) -> bool:
        with self._factory.begin() as session:
            return claim(session, self.name, self.holder, ttl=self.ttl, now=utcnow())

    def _run(self) -> None:
        while not self._stop.wait(self.every):
            self.beat()

    def _begin(self) -> None:
        try:
            self._end = self._lead()
        except Exception:
            log.exception("Could not start the work of the %s lease", self.name)
            self._end = None
            if self.shared:
                try:
                    with self._factory.begin() as session:
                        release(session, self.name, self.holder, utcnow())
                except Exception:
                    log.warning("Could not give up the %s lease", self.name)
            return
        if self.shared:
            log.info("This process holds the %s lease (%s) and runs its work", self.name, self.holder)

    def _finish(self) -> bool:
        end, self._end = self._end, None
        if end is None:
            return False
        try:
            end()
        except Exception:
            log.exception("Stopping the work of the %s lease failed", self.name)
        return True
