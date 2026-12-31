"""The thread that turns waiting events into digests and sends queued mail (see ``service``). It also
clears old notifications."""

import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.integrations import mail
from thingprism.integrations.web import AddressRule

from . import service

log = logging.getLogger("thingprism.mail")
PRUNE_EVERY = timedelta(hours=1)


class Mailer:
    def __init__(
        self,
        factory: sessionmaker[Session],
        box: SecretBox,
        *,
        delay: timedelta,
        rule: Callable[[], AddressRule],
        every: float = 5.0,
    ) -> None:
        """``rule``: which addresses this installation may reach that a user has typed in."""
        self._factory = factory
        self._rule = rule
        self._box = box
        self.delay = delay
        """How long a member's events wait before their digest goes out."""
        self._every = every
        self._pruned_at: datetime | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()

    def start(self) -> None:
        """May be started again after ``stop``. With an event of its own, since a round of the last time may
        still be sending."""
        self._stop = threading.Event()
        threading.Thread(target=self._run, args=(self._stop,), name="mailer", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self, stop: threading.Event) -> None:
        while not stop.wait(self._every):
            try:
                self.tick()
            except Exception:
                log.exception("mail round failed")

    def tick(self) -> int:
        """One round: digests, then every mail that is due. Returns how many were sent."""
        with self._lock:
            return self._round()

    def _round(self) -> int:
        now = utcnow()
        with self._factory() as session:
            service.release_stuck(session, now)
            if self._pruned_at is None or now - self._pruned_at > PRUNE_EVERY:
                service.prune(session, now)
                self._pruned_at = now
            service.compose_digests(session, now, self.delay)
            due = service.claim_due(session, now)
            session.commit()
        sent = 0
        for mail_id in due:
            with self._factory() as session:
                work = service.prepare(session, mail_id, self._box)
                session.commit()
            if work is None:
                continue
            error: mail.MailError | None = None
            try:
                mail.send(*work, rule=self._rule())
            except mail.MailError as exc:
                error = exc
                log.warning("mail %s not sent: %s %s", mail_id, exc.code, exc.detail)
            except Exception:  # one that cannot be written must not keep the others from leaving
                error = mail.MailError("send_failed")
                log.exception("mail %s not sent", mail_id)
            with self._factory() as session:
                service.finish(session, mail_id, error, utcnow())
                session.commit()
            sent += error is None
        return sent
