"""The requests that are running right now, so that they can be stopped and counted.

Taking a key away keeps the next request out, but an answer that is being written can go on for many
minutes. Whoever was removed, or an application that was disconnected, should not get the rest of it.
"""

import asyncio
import contextlib
import threading
import uuid
import weakref
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import NamedTuple

import anyio
from sqlalchemy import event as db_events
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.schemas import Reason

from .callers import Caller, Refused


@dataclass(eq=False, slots=True, weakref_slot=True)
class Running:
    caller: Caller
    request_id: uuid.UUID
    at: datetime
    loop: asyncio.AbstractEventLoop
    cut: "asyncio.Future[Reason]"
    """Holds the reason as soon as somebody stops the request."""
    account_id: uuid.UUID | None = None
    """Who is being asked; ``None`` until somebody is chosen."""

    async def unless_cut[T](self, work: Awaitable[T]) -> T:
        """Wait for ``work``, but no longer than the request may live. Raises ``Refused`` then."""
        task = asyncio.ensure_future(work)
        try:
            await asyncio.wait({task, self.cut}, return_when=asyncio.FIRST_COMPLETED)
            if self.cut.done():
                raise Refused(self.cut.result(), 403)
            return task.result()
        finally:
            if not task.done():
                task.cancel()
                with anyio.CancelScope(shield=True):
                    await asyncio.wait({task})
            if not task.cancelled():
                task.exception()  # looked at, so that nobody reports it as forgotten


class Now(NamedTuple):
    app_id: uuid.UUID
    request_id: uuid.UUID
    account_id: uuid.UUID | None
    at: datetime


class Requests:
    """All of this process. There is one process per installation (``core.lease``)."""

    def __init__(self) -> None:
        # Weak: an answer nobody ever reads is thrown away without a word, and is then not running.
        self._all: weakref.WeakSet[Running] = weakref.WeakSet()
        self._lock = threading.Lock()

    def begin(self, caller: Caller, request_id: uuid.UUID) -> Running:
        """On the event loop that handles the request. ``over`` ends it."""
        loop = asyncio.get_running_loop()
        one = Running(caller, request_id, utcnow(), loop, loop.create_future())
        with self._lock:
            self._all.add(one)
        return one

    def take(self, one: Running, account_id: uuid.UUID, at_once: int | None) -> bool:
        """The account is asked next, unless as many requests as it may answer at the same time are with it
        already. Whoever chose it looked before, but requests that come together all saw a place free."""
        with self._lock:
            if at_once is not None:
                others = sum(o.account_id == account_id for o in self._all if o is not one)
                if others >= at_once:
                    return False
            one.account_id = account_id
        return True

    def let_go(self, one: Running) -> None:
        """The account did not answer it: its place is free, also for this request with another model."""
        with self._lock:
            one.account_id = None

    def over(self, one: Running) -> None:
        with self._lock:
            self._all.discard(one)
        one.cut.cancel()

    def of_app(self, app_id: uuid.UUID) -> int:
        with self._lock:
            return sum(one.caller.app_id == app_id for one in self._all)

    def of_person(self, user_id: uuid.UUID) -> int:
        """Over all applications they have connected, in every workspace."""
        with self._lock:
            return sum(one.caller.user_id == user_id for one in self._all)

    def busy_accounts(self, workspace_id: uuid.UUID) -> dict[uuid.UUID, int]:
        """How many requests each account is answering."""
        with self._lock:
            return Counter(
                one.account_id
                for one in self._all
                if one.caller.workspace_id == workspace_id and one.account_id is not None
            )

    def now(self, workspace_id: uuid.UUID) -> list[Now]:
        """What runs in a workspace at this moment, oldest first."""
        with self._lock:
            found = [one for one in self._all if one.caller.workspace_id == workspace_id]
        found.sort(key=lambda one: one.at)
        return [Now(one.caller.app_id, one.request_id, one.account_id, one.at) for one in found]

    def stop(self, which: Callable[[Caller], bool], why: Reason) -> int:
        """From any thread. Returns how many there were."""
        with self._lock:
            found = [one for one in self._all if which(one.caller)]
        for one in found:
            with contextlib.suppress(RuntimeError):  # its loop has just ended
                one.loop.call_soon_threadsafe(_cut, one, why)
        return len(found)

    def stop_after_commit(self, session: Session, which: Callable[[Caller], bool], why: Reason) -> None:
        """When what forbids them is certain, not before."""
        db_events.listen(session, "after_commit", lambda _: self.stop(which, why), once=True)

    def count(self, workspace_id: uuid.UUID | None = None) -> int:
        with self._lock:
            return sum(workspace_id in (None, one.caller.workspace_id) for one in self._all)


def _cut(one: Running, why: Reason) -> None:
    if not one.cut.done():
        one.cut.set_result(why)


REQUESTS = Requests()
