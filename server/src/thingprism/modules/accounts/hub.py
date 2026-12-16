"""The screen and input of open browser sessions.

A runner pushes the page as JPEG frames a few times a second and receives the member's clicks and
keys in return; the member's browser polls the latest frame and posts input. Nothing here outlives
its session.

Two hubs keep them, with the same methods:

- ``MemoryHub``, in this process's memory: personal mode (SQLite), where one process serves
  everything. A restart ends every session (see ``service.recover_sessions``).
- ``DatabaseHub``, in ``browser_screens`` (PostgreSQL): team mode may run several API processes, and
  the runner's frames and the member's polls can each reach a different one. One row per session
  holds the latest frame and the input waiting for the page; it goes when the session ends.

Every method takes the request's database session; the memory hub does not use it.
"""

import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Protocol

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.runner.protocol import FrameMeta, InputAction

from .models import BrowserScreen, BrowserSession
from .schemas import SessionStatus

MAX_PENDING = 200
WATCH_SECONDS = 6.0
"""A viewer that polled within this time counts as watching."""
VIEW_EVERY = timedelta(seconds=1)
"""``DatabaseHub`` writes down a viewer's poll at most this often."""
LIVE = (SessionStatus.REQUESTED.value, SessionStatus.OPEN.value)


class SessionHub(Protocol):
    def push_frame(
        self, db: Session, session_id: uuid.UUID, jpeg: bytes, meta: FrameMeta
    ) -> tuple[list[InputAction], bool, bool]:
        """Store a frame; return the input waiting for the page, whether the session was closed and
        whether anyone is watching."""
        ...

    def frame(self, db: Session, session_id: uuid.UUID, after: int = 0) -> tuple[bytes | None, int]:
        """The latest frame if it is newer than ``after`` (else None), and its number. Counts as watching."""
        ...

    def page(self, db: Session, session_id: uuid.UUID) -> tuple[int, FrameMeta]:
        """The latest frame's number and what it shows. Counts as watching."""
        ...

    def add_input(self, db: Session, session_id: uuid.UUID, actions: list[InputAction]) -> None: ...

    def close(self, db: Session, session_id: uuid.UUID) -> None:
        """Ask the runner to close the page; the state goes once the runner has seen it."""
        ...

    def forget(self, db: Session, session_id: uuid.UUID) -> None: ...

    def prune(self, db: Session) -> None:
        """Drop what is left of sessions that have ended."""
        ...


def new_session_hub(*, shared: bool) -> SessionHub:
    """``shared``: several processes may serve the installation (PostgreSQL)."""
    return DatabaseHub() if shared else MemoryHub()


# ---------------------------------------------------------------- in this process


@dataclass
class _State:
    frame: bytes | None = None
    seq: int = 0
    meta: FrameMeta = field(default_factory=FrameMeta)
    pushed_at: float = 0.0
    viewed_at: float = 0.0
    actions: deque[InputAction] = field(default_factory=lambda: deque(maxlen=MAX_PENDING))
    closed: bool = False


class MemoryHub:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[uuid.UUID, _State] = {}

    def _state(self, session_id: uuid.UUID) -> _State:
        state = self._sessions.get(session_id)
        if state is None:
            state = self._sessions[session_id] = _State(viewed_at=time.monotonic())
        return state

    def push_frame(
        self, db: Session, session_id: uuid.UUID, jpeg: bytes, meta: FrameMeta
    ) -> tuple[list[InputAction], bool, bool]:
        with self._lock:
            state = self._state(session_id)
            if jpeg:
                state.frame = jpeg
                state.seq += 1
            state.meta = meta
            state.pushed_at = time.monotonic()
            actions = list(state.actions)
            state.actions.clear()
            watching = time.monotonic() - state.viewed_at < WATCH_SECONDS
            return actions, state.closed, watching

    def frame(self, db: Session, session_id: uuid.UUID, after: int = 0) -> tuple[bytes | None, int]:
        with self._lock:
            state = self._state(session_id)
            state.viewed_at = time.monotonic()
            return (state.frame if state.seq > after else None), state.seq

    def page(self, db: Session, session_id: uuid.UUID) -> tuple[int, FrameMeta]:
        with self._lock:
            state = self._state(session_id)
            state.viewed_at = time.monotonic()
            return state.seq, state.meta

    def add_input(self, db: Session, session_id: uuid.UUID, actions: list[InputAction]) -> None:
        with self._lock:
            state = self._state(session_id)
            state.viewed_at = time.monotonic()
            state.actions.extend(actions)

    def close(self, db: Session, session_id: uuid.UUID) -> None:
        with self._lock:
            self._state(session_id).closed = True

    def forget(self, db: Session, session_id: uuid.UUID) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def prune(self, db: Session) -> None:
        with self._lock:
            held = list(self._sessions)
        if not held:
            return
        live = set(
            db.scalars(
                select(BrowserSession.id).where(BrowserSession.id.in_(held), BrowserSession.status.in_(LIVE))
            )
        )
        with self._lock:
            for session_id in held:
                if session_id not in live:
                    self._sessions.pop(session_id, None)


# ---------------------------------------------------------------- in the database


class DatabaseHub:
    """The screens in ``browser_screens``. Pushing a frame and adding input lock the session's row,
    so input is handed to the runner exactly once whichever processes take part."""

    def _row(self, db: Session, session_id: uuid.UUID, *, lock: bool) -> BrowserScreen:
        query = (
            select(BrowserScreen)
            .where(BrowserScreen.session_id == session_id)
            .execution_options(populate_existing=True)
        )
        if lock:
            query = query.with_for_update()
        row = db.scalar(query)
        if row is not None:
            return row
        try:
            with db.begin_nested():
                row = BrowserScreen(
                    session_id=session_id, seq=0, meta={}, pending=[], closed=False, viewed_at=utcnow()
                )
                db.add(row)
        except IntegrityError:
            # The runner and a viewer arrived together; the other made it.
            row = db.scalars(query).one()
        return row

    def _viewed(self, db: Session, session_id: uuid.UUID) -> None:
        now = utcnow()
        db.execute(
            update(BrowserScreen)
            .where(BrowserScreen.session_id == session_id, BrowserScreen.viewed_at < now - VIEW_EVERY)
            .values(viewed_at=now)
            .execution_options(synchronize_session=False)
        )

    def push_frame(
        self, db: Session, session_id: uuid.UUID, jpeg: bytes, meta: FrameMeta
    ) -> tuple[list[InputAction], bool, bool]:
        row = self._row(db, session_id, lock=True)
        now = utcnow()
        actions = [InputAction.model_validate(a) for a in row.pending or []]
        if jpeg:
            row.frame = jpeg
            row.seq += 1
        row.meta = meta.model_dump(mode="json")
        row.pushed_at = now
        if actions:
            row.pending = []
        db.flush()
        watching = (now - row.viewed_at).total_seconds() < WATCH_SECONDS
        return actions, row.closed, watching

    def frame(self, db: Session, session_id: uuid.UUID, after: int = 0) -> tuple[bytes | None, int]:
        seq = db.scalar(select(BrowserScreen.seq).where(BrowserScreen.session_id == session_id))
        if seq is None:
            self._row(db, session_id, lock=False)
            return None, 0
        self._viewed(db, session_id)
        if seq <= after:
            return None, seq
        # Read the number again with the frame: a newer one may have come meanwhile.
        found = db.execute(
            select(BrowserScreen.frame, BrowserScreen.seq).where(BrowserScreen.session_id == session_id)
        ).first()
        return (found[0], found[1]) if found is not None else (None, seq)

    def page(self, db: Session, session_id: uuid.UUID) -> tuple[int, FrameMeta]:
        found = db.execute(
            select(BrowserScreen.seq, BrowserScreen.meta).where(BrowserScreen.session_id == session_id)
        ).first()
        if found is None:
            self._row(db, session_id, lock=False)
            return 0, FrameMeta()
        self._viewed(db, session_id)
        return found[0], FrameMeta.model_validate(found[1] or {})

    def add_input(self, db: Session, session_id: uuid.UUID, actions: list[InputAction]) -> None:
        row = self._row(db, session_id, lock=True)
        waiting = [*(row.pending or []), *(a.model_dump(mode="json") for a in actions)]
        row.pending = waiting[-MAX_PENDING:]
        row.viewed_at = utcnow()
        db.flush()

    def close(self, db: Session, session_id: uuid.UUID) -> None:
        row = self._row(db, session_id, lock=True)
        row.closed = True
        db.flush()

    def forget(self, db: Session, session_id: uuid.UUID) -> None:
        db.execute(delete(BrowserScreen).where(BrowserScreen.session_id == session_id))

    def prune(self, db: Session) -> None:
        live = select(BrowserSession.id).where(BrowserSession.status.in_(LIVE))
        db.execute(delete(BrowserScreen).where(BrowserScreen.session_id.not_in(live)))
