"""What has to be looked at from time to time and belongs to no thread of its own: old things are thrown
away once an hour, and once a minute members near their limit are told. Each module says itself what is
to be done; here is only the list and the thread that asks."""

import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.db import utcnow
from thingprism.modules.devices import pairing
from thingprism.modules.devices import watching as computers
from thingprism.modules.pools import service as pools
from thingprism.modules.transfer import service as transfer
from thingprism.modules.usage import service as usage
from thingprism.modules.vault import service as vault

log = logging.getLogger("thingprism")

EVERY = 15.0
Job = Callable[[Session, datetime], None]
JOBS: tuple[tuple[timedelta, Job], ...] = (
    (timedelta(0), computers.look),
    (timedelta(minutes=1), usage.settle_twins),
    (timedelta(minutes=1), usage.tell),
    (timedelta(hours=1), pools.forget_old_bindings),
    (timedelta(hours=1), usage.forget_old),
    (timedelta(hours=1), pairing.sweep),
    (timedelta(hours=1), vault.sweep),
    (timedelta(minutes=10), transfer.tidy_moves),
)
"""How often, and what."""


class Housekeeper:
    def __init__(self, factory: sessionmaker[Session], *, every: float = EVERY) -> None:
        self._factory = factory
        self._every = every
        self._due: dict[Job, datetime] = {}
        self._stop = threading.Event()

    def start(self) -> None:
        self._stop.clear()
        threading.Thread(target=self._run, name="housekeeping", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(self._every):
            self.tick(utcnow())

    def tick(self, now: datetime) -> None:
        for often, job in JOBS:
            if self._due.get(job, now) > now:
                continue
            self._due[job] = now + often
            try:
                with self._factory.begin() as session:
                    job(session, now)
            except Exception:
                # One job's trouble must not keep the others from running.
                log.exception("housekeeping failed: %s", job.__name__)
