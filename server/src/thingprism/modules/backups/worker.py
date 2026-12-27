"""Makes the daily backup when it is time."""

import logging
import threading

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.config import Settings
from thingprism.core.db import utcnow

from . import service

log = logging.getLogger("thingprism.backup")
EVERY = 60.0


class DailyBackup:
    def __init__(self, factory: sessionmaker[Session], settings: Settings, engine: Engine) -> None:
        self._factory = factory
        self._settings = settings
        self._engine = engine
        self._stop = threading.Event()

    def start(self) -> None:
        self._stop.clear()
        threading.Thread(target=self._run, name="daily-backup", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(EVERY):
            try:
                self.tick()
            except Exception:
                log.exception("looking after the backups failed")

    def tick(self) -> bool:
        """Whether one was tried. The database is not held while the backup is written."""
        now = utcnow()
        with self._factory.begin() as session:
            if not service.due(session, self._settings, now):
                return False
        problem = service.try_daily(self._settings, self._engine, now)
        with self._factory.begin() as session:
            service.remember(session, now, problem)
        return True
