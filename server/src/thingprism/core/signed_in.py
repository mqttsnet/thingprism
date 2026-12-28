"""What stays open ends with the right it was opened with.

A request asks once who is there and what they may see. A stream goes on for a minute, so a computer that
was signed out, or a member who was removed, would keep listening until then. A route that streams says::

    StreamingResponse(while_signed_in(request, events()), ...)

Whoever checks a right notes it on the request (``remember``), and whoever ends one says so (``ended``):
when that is committed, the streams that were opened with it close. Their pages connect again by themselves
and are asked again, so a right that only changed goes on as it is now.

Used by ``identity`` for the sign-in and by ``workspace`` for the membership; other routes need only
``while_signed_in``.
"""

import asyncio
import contextlib
import threading
import time
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Collection, Iterator

from fastapi import Request
from sqlalchemy import event as db_events
from sqlalchemy.orm import Session, SessionTransaction

Right = uuid.UUID | tuple[uuid.UUID, uuid.UUID]
"""A sign-in or a computer by its ID, or a membership as (workspace, user)."""

_PENDING = "thingprism.ended_rights"
REMEMBER_SECONDS = 300.0

now = time.monotonic
"""The time for ``remember``: taken before the database is asked."""


class _Streams:
    """The open streams of this process, by the rights they depend on."""

    def __init__(self) -> None:
        self._open: dict[Right, set[tuple[asyncio.AbstractEventLoop, asyncio.Event]]] = {}
        self._ended: dict[Right, float] = {}
        """What ended a moment ago: a stream that is just being opened must not miss it."""
        self._lock = threading.Lock()

    @contextlib.contextmanager
    def watch(self, rights: dict[Right, float]) -> Iterator[asyncio.Event]:
        """An event that is set when one of ``rights`` ends, or did since it was checked."""
        over = asyncio.Event()
        entry = (asyncio.get_running_loop(), over)
        with self._lock:
            for right, checked in rights.items():
                if self._ended.get(right, float("-inf")) >= checked:
                    over.set()
                self._open.setdefault(right, set()).add(entry)
        try:
            yield over
        finally:
            with self._lock:
                for right in rights:
                    entries = self._open.get(right, set())
                    entries.discard(entry)
                    if not entries:
                        self._open.pop(right, None)

    def end(self, rights: Collection[Right]) -> None:
        at = now()
        with self._lock:
            self._ended = {r: then for r, then in self._ended.items() if at - then < REMEMBER_SECONDS}
            for right in rights:
                self._ended[right] = at
                for loop, over in self._open.get(right, ()):
                    with contextlib.suppress(RuntimeError):  # its loop is closed: nobody is there any more
                        loop.call_soon_threadsafe(over.set)


_streams = _Streams()


def remember(request: Request, right: Right, checked: float) -> None:
    """The request is allowed because of ``right``; ``checked`` is ``now()`` from before it was looked up."""
    held: dict[Right, float] | None = getattr(request.state, "rights", None)
    if held is None:
        held = request.state.rights = {}
    held.setdefault(right, checked)


async def while_signed_in(request: Request, items: AsyncIterator[str]) -> AsyncGenerator[str]:
    """``items`` until they end, or until a right of the request does."""
    rights: dict[Right, float] | None = getattr(request.state, "rights", None)
    if not rights:
        raise RuntimeError("while_signed_in needs a route that asks who is signed in")
    with _streams.watch(rights) as over:
        ending = asyncio.ensure_future(over.wait())
        upcoming: asyncio.Future[str] | None = None
        try:
            while not over.is_set():
                upcoming = asyncio.ensure_future(anext(items))
                await asyncio.wait({upcoming, ending}, return_when=asyncio.FIRST_COMPLETED)
                if over.is_set():
                    return
                try:
                    item = upcoming.result()
                except StopAsyncIteration:
                    return
                yield item
        finally:
            ending.cancel()
            if upcoming is not None and not upcoming.done():
                upcoming.cancel()
                with contextlib.suppress(asyncio.CancelledError, StopAsyncIteration):
                    await upcoming
            if isinstance(items, AsyncGenerator):
                await items.aclose()


def ended(session: Session, rights: Collection[Right]) -> None:
    """These end, or change, in this transaction. Harmless when only a savepoint in it is taken back: the
    pages connect again."""
    session.info.setdefault(_PENDING, set()).update(rights)


@db_events.listens_for(Session, "after_commit")
def _committed(session: Session) -> None:
    if session.info.get(_PENDING) and session.get_nested_transaction() is None:
        _streams.end(session.info.pop(_PENDING))


@db_events.listens_for(Session, "after_transaction_end")
def _closed(session: Session, transaction: SessionTransaction) -> None:
    if transaction.parent is None:
        session.info.pop(_PENDING, None)
