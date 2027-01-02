"""Hears that something of a list was changed, so that the others have it soon.

It is a hint and nothing more: the list is compared as a whole (``noting``), and once in a while without
any hint."""

import uuid
from collections.abc import Callable
from functools import partial
from typing import Any

from sqlalchemy import event as db_events
from sqlalchemy import inspect
from sqlalchemy.orm import Session, UOWTransaction

from thingprism.core.bell import after_commit

from .kept import LISTED

COMPUTERS = "devices"
"""The others show what this one is called. Everything else there changes all the time and is its own."""

_listeners: list[Callable[[uuid.UUID], None]] = []


def listen(listener: Callable[[uuid.UUID], None]) -> Callable[[], None]:
    """``listener(workspace_id)`` after every commit that changed something. Returns how to stop it."""
    _listeners.append(listener)
    return lambda: _listeners.remove(listener) if listener in _listeners else None


@db_events.listens_for(Session, "after_flush")
def _flushed(session: Session, _context: UOWTransaction) -> None:
    if not _listeners:
        return
    rows = (*session.new, *session.dirty, *session.deleted)
    for workspace_id in {row.workspace_id for row in rows if _is_ours(row)}:
        for listener in _listeners:
            after_commit(session, partial(listener, workspace_id))


def _is_ours(row: Any) -> bool:
    if row.__tablename__ == COMPUTERS:
        return bool(inspect(row).attrs.name.history.has_changes())
    return row.__tablename__ in LISTED
