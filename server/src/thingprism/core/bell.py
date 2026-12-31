"""Lets whoever waits for something start at once instead of at the next look into the database.

    bell.ring_after_commit(session, user_id)      whoever wrote something
    seen = bell.count(user_id); ...; bell.wait(user_id, seen, 25)      whoever waits for it

In this process only, which is the only one (``core.lease``)."""

import threading
import uuid
from collections import defaultdict
from collections.abc import Callable

from sqlalchemy import event as db_events
from sqlalchemy.orm import Session, SessionTransaction

_THEN = "thingprism.bell.then"


class Bell:
    def __init__(self) -> None:
        self._changed = threading.Condition()
        self._rings: dict[uuid.UUID, int] = defaultdict(int)

    def ring(self, whose: uuid.UUID) -> None:
        with self._changed:
            self._rings[whose] += 1
            self._changed.notify_all()

    def ring_after_commit(self, session: Session, whose: uuid.UUID) -> None:
        after_commit(session, lambda: self.ring(whose))

    def count(self, whose: uuid.UUID) -> int:
        with self._changed:
            return self._rings[whose]

    def wait(self, whose: uuid.UUID, seen: int, timeout: float) -> None:
        with self._changed:
            self._changed.wait_for(lambda: self._rings[whose] != seen, timeout)


def after_commit(session: Session, do: Callable[[], None]) -> None:
    session.info.setdefault(_THEN, []).append(do)


@db_events.listens_for(Session, "after_commit")
def _committed(session: Session) -> None:
    """The end of a savepoint is told in the same way. Then nobody else sees the change yet: whoever is
    woken finds nothing, and sleeps until the next look."""
    if session.get_nested_transaction() is None:
        for do in session.info.pop(_THEN, ()):
            do()


@db_events.listens_for(Session, "after_transaction_end")
def _ended(session: Session, transaction: SessionTransaction) -> None:
    if transaction.parent is None:
        session.info.pop(_THEN, None)
