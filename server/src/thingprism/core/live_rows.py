"""Tables whose changes open pages hear of by themselves (``core.live``).

    follow(Pool, "pools", permission="pools.read")

From then on every ``Pool`` that is added, changed or deleted through a session is told once per
transaction, wherever in the program that happens. Nobody has to remember to say it at each place that
writes, and a new place cannot forget it. Changes with ``session.execute(update(…))`` are not seen.
"""

import uuid
from collections.abc import Callable, Collection
from dataclasses import dataclass
from typing import Any

from sqlalchemy import event as db_events
from sqlalchemy import inspect
from sqlalchemy.orm import Session, UOWTransaction

from . import live


@dataclass(frozen=True, slots=True)
class _Rule:
    tell: Callable[[Session, Any], None]
    quiet: frozenset[str]
    when: Callable[[Any], bool]


_rules: dict[type, list[_Rule]] = {}


def follow(
    model: type,
    what: str,
    *,
    permission: str | None,
    id: Callable[[Any], uuid.UUID | None] = lambda row: getattr(row, "id", None),
    user_id: Callable[[Any], uuid.UUID | None] = lambda _row: None,
    device_id: Callable[[Any], uuid.UUID | None] = lambda _row: None,
    quiet: Collection[str] = (),
    when: Callable[[Any], bool] = lambda _row: True,
) -> None:
    """``quiet``: columns that change without anybody wanting to know, such as when something was used
    last. ``when``: which rows are told about at all. The rest is as in ``live.changed``."""

    def tell(session: Session, row: Any) -> None:
        live.changed(
            session,
            row.workspace_id,
            what,
            id(row),
            permission=permission,
            user_id=user_id(row),
            device_id=device_id(row),
        )

    follow_with(model, tell, quiet=quiet, when=when)


def follow_with(
    model: type,
    tell: Callable[[Session, Any], None],
    *,
    quiet: Collection[str] = (),
    when: Callable[[Any], bool] = lambda _row: True,
) -> None:
    """The same for an event of one's own: ``tell(session, row)`` says it."""
    _rules.setdefault(model, []).append(_Rule(tell, frozenset(quiet) | {"updated_at"}, when))


@db_events.listens_for(Session, "after_flush")
def _flushed(session: Session, _context: UOWTransaction) -> None:
    if not _rules:
        return
    for row in [*session.new, *session.deleted]:
        for rule in _rules.get(type(row), ()):
            if rule.when(row):
                rule.tell(session, row)
    for row in session.dirty:
        rules = _rules.get(type(row))
        if not rules:
            continue
        changed = {a.key for a in inspect(row).attrs if a.history.has_changes()}
        for rule in rules:
            if changed - rule.quiet and rule.when(row):
                rule.tell(session, row)
