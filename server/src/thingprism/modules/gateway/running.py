"""The requests that are running right now, so that they can be stopped and counted across replicas.

Taking a key away keeps the next request out, but an answer that is being written can go on for many
minutes. Whoever was removed, or an application that was disconnected, should not get the rest of it.

``configure(shared=True)`` and ``InFlightRelay`` mirror them to ``gateway_in_flight``, for several processes
on one PostgreSQL database. The server does not switch that on: one process serves an installation
(``core.lease``), every request would write to the database three times on the event loop, which holds up all
the others, and the rows of a process that was killed would keep an account busy for half an hour.
"""

import asyncio
import contextlib
import logging
import secrets
import threading
import uuid
import weakref
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import NamedTuple

import anyio
from sqlalchemy import delete, func, select, update
from sqlalchemy import event as db_events
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.db import utcnow
from thingprism.core.schemas import Reason

from .callers import Caller, Refused
from .models import GatewayInFlight

log = logging.getLogger("thingprism.gateway.running")

STALE_AFTER = timedelta(minutes=30)
POLL_SECONDS = 1.0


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
    """In-flight gateway requests of this process."""

    def __init__(self, *, replica_id: str | None = None) -> None:
        # Weak: an answer nobody ever reads is thrown away without a word, and is then not running.
        self._all: weakref.WeakSet[Running] = weakref.WeakSet()
        self._lock = threading.Lock()
        self.replica_id = replica_id or secrets.token_hex(8)
        self._factory: sessionmaker[Session] | None = None
        self._shared = False

    def configure(self, factory: sessionmaker[Session] | None, *, shared: bool = False) -> None:
        """Enable or disable cross-replica DB mirroring (PostgreSQL team mode)."""
        with self._lock:
            self._factory = factory if shared else None
            self._shared = bool(shared and factory is not None)

    def begin(self, caller: Caller, request_id: uuid.UUID) -> Running:
        """On the event loop that handles the request. ``over`` ends it."""
        loop = asyncio.get_running_loop()
        at = utcnow()
        one = Running(caller, request_id, at, loop, loop.create_future())
        with self._lock:
            self._all.add(one)
            factory = self._factory if self._shared else None
        if factory is not None:
            with contextlib.suppress(Exception), factory.begin() as session:
                session.add(
                    GatewayInFlight(
                        request_id=request_id,
                        workspace_id=caller.workspace_id,
                        app_id=caller.app_id,
                        user_id=caller.user_id,
                        account_id=None,
                        replica_id=self.replica_id,
                        started_at=at,
                    )
                )
        return one

    def set_account(self, one: Running, account_id: uuid.UUID) -> None:
        """Record which upstream account is currently serving this request."""
        one.account_id = account_id
        with self._lock:
            factory = self._factory if self._shared else None
        if factory is not None:
            with contextlib.suppress(Exception), factory.begin() as session:
                session.execute(
                    update(GatewayInFlight)
                    .where(GatewayInFlight.request_id == one.request_id)
                    .values(account_id=account_id)
                )

    def take(self, one: Running, account_id: uuid.UUID, at_once: int | None) -> bool:
        """``set_account``, unless as many requests as the account may answer at the same time are with it
        already. Whoever chose it looked before, but requests that come together all saw a place free."""
        with self._lock:
            if at_once is not None:
                others = sum(o.account_id == account_id for o in self._all if o is not one)
                if others >= at_once:
                    return False
            one.account_id = account_id
        self.set_account(one, account_id)
        return True

    def let_go(self, one: Running) -> None:
        """The account did not answer it: its place is free, also for this request with another model."""
        with self._lock:
            one.account_id = None

    def over(self, one: Running) -> None:
        with self._lock:
            self._all.discard(one)
            factory = self._factory if self._shared else None
        one.cut.cancel()
        if factory is not None:
            with contextlib.suppress(Exception), factory.begin() as session:
                session.execute(delete(GatewayInFlight).where(GatewayInFlight.request_id == one.request_id))

    def of_app(self, app_id: uuid.UUID) -> int:
        with self._lock:
            return sum(one.caller.app_id == app_id for one in self._all)

    def of_person(self, user_id: uuid.UUID) -> int:
        """Over all applications they have connected, in every workspace."""
        with self._lock:
            return sum(one.caller.user_id == user_id for one in self._all)

    def busy_accounts(
        self, workspace_id: uuid.UUID, *, session: Session | None = None
    ) -> dict[uuid.UUID, int]:
        """Active in-flight request count per account in a workspace (cross-replica when shared)."""
        with self._lock:
            shared = self._shared
            factory = self._factory
            local: dict[uuid.UUID, int] = {}
            for one in self._all:
                if one.caller.workspace_id == workspace_id and one.account_id is not None:
                    local[one.account_id] = local.get(one.account_id, 0) + 1
        if not shared:
            return local
        cutoff = utcnow() - STALE_AFTER

        def query_counts(db: Session) -> dict[uuid.UUID, int]:
            rows = db.execute(
                select(GatewayInFlight.account_id, func.count())
                .where(
                    GatewayInFlight.workspace_id == workspace_id,
                    GatewayInFlight.account_id.is_not(None),
                    GatewayInFlight.started_at >= cutoff,
                )
                .group_by(GatewayInFlight.account_id)
            ).all()
            return {aid: int(cnt) for aid, cnt in rows if aid is not None}

        try:
            if session is not None:
                return query_counts(session)
            if factory is not None:
                with factory() as db:
                    return query_counts(db)
        except Exception:
            log.debug("Falling back to local in-flight counts", exc_info=True)
        return local

    def now(self, workspace_id: uuid.UUID) -> list[Now]:
        """What runs in a workspace at this moment, oldest first."""
        with self._lock:
            found = [one for one in self._all if one.caller.workspace_id == workspace_id]
        found.sort(key=lambda one: one.at)
        return [Now(one.caller.app_id, one.request_id, one.account_id, one.at) for one in found]

    def stop(self, which: Callable[[Caller], bool], why: Reason) -> int:
        """From any thread. Returns how many local requests were signalled."""
        with self._lock:
            found = [one for one in self._all if which(one.caller)]
        for one in found:
            with contextlib.suppress(RuntimeError):  # its loop has just ended
                one.loop.call_soon_threadsafe(_cut, one, why)
        return len(found)

    def stop_after_commit(
        self,
        session: Session,
        which: Callable[[Caller], bool],
        why: Reason,
        *,
        app_id: uuid.UUID | None = None,
        user_id: uuid.UUID | None = None,
        workspace_id: uuid.UUID | None = None,
    ) -> None:
        """Stop matching local requests once committed, and mark remote replica rows when shared."""
        if self._shared and (app_id is not None or user_id is not None):
            stmt = update(GatewayInFlight).where(
                GatewayInFlight.replica_id != self.replica_id,
                GatewayInFlight.stop_reason.is_(None),
            )
            if app_id is not None:
                stmt = stmt.where(GatewayInFlight.app_id == app_id)
            if user_id is not None:
                stmt = stmt.where(GatewayInFlight.user_id == user_id)
            if workspace_id is not None:
                stmt = stmt.where(GatewayInFlight.workspace_id == workspace_id)
            session.execute(stmt.values(stop_reason=why.model_dump(mode="json")))
        db_events.listen(session, "after_commit", lambda _: self.stop(which, why), once=True)

    def poll_remote_stops(self) -> int:
        """Deliver remote stop signals targeting this replica and prune stale in-flight rows."""
        with self._lock:
            factory = self._factory if self._shared else None
        if factory is None:
            return 0
        now = utcnow()
        with factory.begin() as session:
            rows = list(
                session.scalars(
                    select(GatewayInFlight).where(
                        GatewayInFlight.replica_id == self.replica_id,
                        GatewayInFlight.stop_reason.is_not(None),
                    )
                )
            )
            signals = [(r.request_id, r.stop_reason) for r in rows]
            if rows:
                session.execute(
                    delete(GatewayInFlight).where(
                        GatewayInFlight.request_id.in_([r.request_id for r in rows])
                    )
                )
            session.execute(delete(GatewayInFlight).where(GatewayInFlight.started_at < now - STALE_AFTER))
        if not signals:
            return 0
        by_id = {req_id: raw for req_id, raw in signals}
        with self._lock:
            targets = [one for one in self._all if one.request_id in by_id]
        cut = 0
        for one in targets:
            try:
                why = Reason.model_validate(by_id[one.request_id])
            except Exception:
                log.debug("Skipping malformed remote stop reason for %s", one.request_id)
                continue
            with contextlib.suppress(RuntimeError):
                one.loop.call_soon_threadsafe(_cut, one, why)
                cut += 1
        return cut

    def clear_replica(self) -> None:
        """Remove this replica's leftover rows on clean shutdown."""
        with self._lock:
            factory = self._factory if self._shared else None
        if factory is not None:
            with contextlib.suppress(Exception), factory.begin() as session:
                session.execute(delete(GatewayInFlight).where(GatewayInFlight.replica_id == self.replica_id))

    def count(self, workspace_id: uuid.UUID | None = None) -> int:
        with self._lock:
            return sum(workspace_id in (None, one.caller.workspace_id) for one in self._all)


class InFlightRelay:
    """Polls ``gateway_in_flight`` for remote cancellation signals in multi-replica PostgreSQL mode."""

    def __init__(self, target: Requests, *, poll_seconds: float = POLL_SECONDS) -> None:
        self._target = target
        self._poll = poll_seconds
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="gateway-in-flight", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=5.0)
        self._target.clear_replica()

    def _run(self) -> None:
        while not self._stop.wait(self._poll):
            try:
                self._target.poll_remote_stops()
            except Exception:
                log.debug("Gateway in-flight relay poll failed", exc_info=True)


def _cut(one: Running, why: Reason) -> None:
    if not one.cut.done():
        one.cut.set_result(why)


REQUESTS = Requests()
