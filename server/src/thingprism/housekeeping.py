"""What gets old is thrown away, once an hour. Each module says itself what that is and for how long it
keeps it; here is only the list of them and the thread that asks."""

import logging
import threading
from collections.abc import Callable
from datetime import datetime

from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.db import utcnow
from thingprism.modules.pools import service as pools
from thingprism.modules.usage import service as usage

log = logging.getLogger("thingprism")

EVERY = 3600.0
JOBS: tuple[Callable[[Session, datetime], None], ...] = (pools.forget_old_bindings, usage.forget_old)


class Housekeeper:
    def __init__(self, factory: sessionmaker[Session], *, every: float = EVERY) -> None:
        self._factory = factory
        self._every = every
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
        for job in JOBS:
            try:
                with self._factory.begin() as session:
                    job(session, now)
            except Exception:
                # One job's trouble must not keep the others from running.
                log.exception("housekeeping failed: %s", job.__name__)
