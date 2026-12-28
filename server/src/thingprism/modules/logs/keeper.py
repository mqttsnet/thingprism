"""Keeps the events of ``core.trace``: takes them from any thread at once, and writes them to the
database from its own.

The action that reports an event may still fail and roll back; its events must stay, above all then.
So they never go through the action's transaction. They wait in memory for a moment and are written
together. An event the database does not take is dropped after a warning, and only that one; so are all
that wait when there is no database to write to. An action is never held up by its log.
"""

import json
import logging
import threading
import uuid
from collections import deque
from collections.abc import Iterable
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import ColumnElement, and_, delete, or_, select, update
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.db import collided, utcnow
from thingprism.core.ids import uuid7
from thingprism.core.trace import LogEvent, set_receiver
from thingprism.modules.workspace import service as workspace

from . import files
from .models import LogEventRow, LogRef, LogSettings
from .schemas import LogSettingsIO

log = logging.getLogger("thingprism.logs")

FLUSH_SECONDS = 0.5
WAITING_MAX = 20_000
"""More than this waiting means the database does not keep up: the oldest are dropped."""
SAME_WITHIN = timedelta(minutes=1)
TIDY_EVERY = timedelta(hours=1)
ERRORS_KEPT = 3
"""Errors stay this many times longer."""
DEFAULTS = LogSettingsIO()
NO_DATABASE = (OperationalError, InterfaceError, PoolTimeout)
"""Then no single event is at fault, and trying each would only take long."""


class LogKeeper:
    def __init__(self, factory: sessionmaker[Session], data_dir: Path) -> None:
        self._factory = factory
        self._data_dir = data_dir
        self._waiting: deque[tuple[uuid.UUID, LogEvent]] = deque(maxlen=WAITING_MAX)
        self._repeats: dict[str, tuple[uuid.UUID, datetime]] = {}
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._writing = threading.Lock()
        self._tidied: datetime | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._stop.clear()
        set_receiver(self.take)
        self._thread = threading.Thread(target=self._run, name="logs", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        set_receiver(None)
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        self.flush()

    def take(self, event: LogEvent) -> None:
        # The ID is given here, so that the order is that of happening and not of writing.
        self._waiting.append((uuid7(), event))
        self._wake.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(timeout=30)
            self._stop.wait(FLUSH_SECONDS)  # what belongs together is written together
            self._wake.clear()
            self.flush()
            now = utcnow()
            if self._tidied is None or now - self._tidied > TIDY_EVERY:
                self._tidied = now
                self._tidy(now)

    def flush(self) -> None:
        """Write what is waiting. Reading the log does this first, so it never misses the last second."""
        with self._writing:
            batch: list[tuple[uuid.UUID, LogEvent]] = []
            while self._waiting:
                batch.append(self._waiting.popleft())
            if batch:
                self._keep(batch)

    def _keep(self, batch: list[tuple[uuid.UUID, LogEvent]]) -> None:
        """Together if that works. Else each half for itself, down to the one event that is at fault: it may
        come from a computer of one member, and the others' events have nothing to do with it."""
        before = self._repeats
        try:
            with self._factory.begin() as session:
                self._write(session, batch)
        except Exception as exc:
            self._repeats = before  # what was not written cannot be counted on
            if isinstance(exc, NO_DATABASE) and not collided(exc):
                log.exception("%d log events were not kept", len(batch))
                return
            if len(batch) == 1:
                [(_, ev)] = batch
                where = ev.refs.get("device_id", "this server")
                log.warning("a log event was not kept: %r from %s (%s)", ev.code, where, type(exc).__name__)
                return
            half = len(batch) // 2
            self._keep(batch[:half])
            self._keep(batch[half:])

    def _write(self, session: Session, batch: list[tuple[uuid.UUID, LogEvent]]) -> None:
        known = set(workspace.workspace_ids(session))
        refs: list[LogRef] = []
        for event_id, ev in batch:
            if ev.workspace_id is not None and ev.workspace_id not in known:
                continue  # the workspace is gone, and its log with it
            if self._repeated(session, event_id, ev):
                continue
            session.add(
                LogEventRow(
                    id=event_id,
                    workspace_id=ev.workspace_id,
                    at=ev.at,
                    trace_id=ev.trace_id,
                    level=ev.level,
                    area=ev.area,
                    code=ev.code,
                    text=ev.text,
                    params=ev.params,
                    step=ev.step,
                    state=ev.state,
                    reason=ev.reason,
                    duration_ms=ev.duration_ms,
                    refs=ev.refs,
                    detail=ev.detail,
                    hint=ev.hint,
                    action=ev.action,
                    count=1,
                )
            )
            refs += [LogRef(ref_id=r, event_id=event_id) for r in _uuids(ev.refs.values())]
        session.flush()
        session.add_all(refs)

    def _repeated(self, session: Session, event_id: uuid.UUID, ev: LogEvent) -> bool:
        """The same single event within a minute is counted, not written again. Steps of an action are
        never merged: a trace must be whole."""
        if ev.state is not None or ev.step is not None:
            return False
        why = ev.reason.code if ev.reason else None
        key = json.dumps([str(ev.workspace_id), ev.code, ev.text, why, sorted(ev.refs.items())])
        # A new dict each time, so that ``_keep`` can go back to the one before.
        self._repeats = {k: v for k, v in self._repeats.items() if abs(ev.at - v[1]) < SAME_WITHIN}
        first = self._repeats.get(key)
        if first is None:
            self._repeats[key] = (event_id, ev.at)
            return False
        session.flush()  # the first one may be in this very batch
        session.execute(
            update(LogEventRow).where(LogEventRow.id == first[0]).values(count=LogEventRow.count + 1)
        )
        return True

    def _tidy(self, now: datetime) -> None:
        try:
            files.prune(self._data_dir)
            with self._factory.begin() as session:
                forget(session, now)
                files.set_detailed(detailed(session, now))
        except Exception:
            log.exception("tidying the log failed")


def _uuids(values: Iterable[str]) -> set[uuid.UUID]:
    out: set[uuid.UUID] = set()
    for value in values:
        try:
            out.add(uuid.UUID(value))
        except ValueError:
            continue
    return out


def forget(session: Session, now: datetime) -> None:
    """Delete what is older than each workspace wants, errors later than the rest."""
    chosen = {s.workspace_id: s.keep_days for s in session.scalars(select(LogSettings))}
    for workspace_id, days in chosen.items():
        _delete_older(session, now, days, LogEventRow.workspace_id == workspace_id)
    others = or_(LogEventRow.workspace_id.is_(None), LogEventRow.workspace_id.not_in(list(chosen)))
    _delete_older(session, now, DEFAULTS.keep_days, others)


def _delete_older(session: Session, now: datetime, days: int, whose: ColumnElement[bool]) -> None:
    old = LogEventRow.at < now - timedelta(days=days)
    very_old = LogEventRow.at < now - timedelta(days=days * ERRORS_KEPT)
    session.execute(delete(LogEventRow).where(whose, or_(very_old, and_(old, LogEventRow.level != "error"))))


def detailed(session: Session, now: datetime) -> bool:
    """Whether any workspace has asked for detailed technical logging, for the time being."""
    asked = select(LogSettings.workspace_id).where(LogSettings.detailed_until > now).limit(1)
    return session.scalar(asked) is not None
