"""The thread that makes the automatic update check when it is due."""

import logging
import threading

from sqlalchemy.orm import Session, sessionmaker

from . import service

log = logging.getLogger("thingprism.updates")

EVERY = 600.0
"""Seconds between looks at whether a check is due."""
START_DELAY = 60.0
"""The first look waits this long, so starting the server never waits for GitHub."""


class UpdateChecker:
    def __init__(
        self,
        factory: sessionmaker[Session],
        ctx: service.Context,
        *,
        every: float = EVERY,
        start_delay: float = START_DELAY,
    ) -> None:
        self._factory = factory
        self._ctx = ctx
        self._every = every
        self._start_delay = start_delay
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="update-check", daemon=True)

    def start(self) -> None:
        if self._ctx.enabled:
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        wait = self._start_delay
        while not self._stop.wait(wait):
            wait = self._every
            try:
                service.run_due(self._factory, self._ctx)
            except Exception:
                log.exception("update check round failed")
