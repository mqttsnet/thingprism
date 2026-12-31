"""Keeps the list the same while the application runs: one thread waits for the server to have something
new, another one exchanges when there is something, here or there.

A change is not sent at once but a moment later, together with those that follow it: a list of many accounts
takes a while to compare, and nobody else can change it meanwhile.
"""

import logging
import threading
import time
import uuid
from collections import defaultdict
from contextlib import closing

from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.runner.link import LinkError

from . import watching
from .exchanging import Tools, exchange
from .models import SyncHere
from .starting import Invitation

log = logging.getLogger("thingprism.sync")
LOOK_SECONDS = 2.0


class Syncer:
    """One for the application (``app.state.syncer``)."""

    def __init__(
        self,
        tools: Tools,
        *,
        quiet: float = 2.0,
        at_most: float = 10.0,
        by_itself: float = 300.0,
        again: float = 5.0,
        wait_seconds: float = 25.0,
    ) -> None:
        """``quiet``: so long nothing was changed before it is sent, but ``at_most`` so long after the first
        change. ``by_itself``: how often it is compared without any reason. ``again``: after something was in
        the way, longer each time."""
        self.tools = tools
        self.invitations: dict[uuid.UUID, Invitation] = {}
        self._quiet, self._at_most, self._by_itself = quiet, at_most, by_itself
        self._again, self._wait = again, wait_seconds
        self._locks: dict[uuid.UUID, threading.Lock] = defaultdict(threading.Lock)
        self._changed: dict[uuid.UUID, threading.Event] = defaultdict(threading.Event)
        self._running: dict[uuid.UUID, tuple[threading.Thread, threading.Thread]] = {}
        self._stop = threading.Event()
        self._deafen = lambda: None

    # -------------------------------------------------------------- the application's

    def start(self) -> None:
        # Another event, not the same one again: a thread of before that still waits for the server must not
        # take a new start for its own.
        self._stop, self._running = threading.Event(), {}
        self._deafen = watching.listen(self.poke)
        threading.Thread(target=self._run, args=(self._stop,), name="sync", daemon=True).start()

    def stop(self) -> None:
        self._deafen()
        self._stop.set()
        for event in list(self._changed.values()):
            event.set()

    def poke(self, workspace_id: uuid.UUID) -> None:
        self._changed[workspace_id].set()

    # -------------------------------------------------------------- exchanging

    def exchange(self, workspace_id: uuid.UUID, *, first: bool = False) -> bool:
        """Now, and by nobody else at the same time."""
        with self._locks[workspace_id]:
            return exchange(self.tools, workspace_id, first=first)

    def alone(self, workspace_id: uuid.UUID) -> threading.Lock:
        """While a computer joins or leaves, nothing is exchanged."""
        return self._locks[workspace_id]

    # -------------------------------------------------------------- the threads

    def _run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                for workspace_id in self._active():
                    if not any(t.is_alive() for t in self._running.get(workspace_id, ())):
                        self._begin(workspace_id, stop)
            except Exception:
                log.exception("sync could not be started")
            stop.wait(LOOK_SECONDS)

    def _active(self) -> list[uuid.UUID]:
        with self.tools.factory() as session:
            return list(session.scalars(select(SyncHere.workspace_id).where(SyncHere.state == "on")))

    def _begin(self, workspace_id: uuid.UUID, stop: threading.Event) -> None:
        self.poke(workspace_id)
        works = (self._work, self._listen)
        threads = [
            threading.Thread(target=w, args=(workspace_id, stop), name=f"sync{w.__name__}", daemon=True)
            for w in works
        ]
        self._running[workspace_id] = (threads[0], threads[1])
        for thread in threads:
            thread.start()

    def _work(self, workspace_id: uuid.UUID, stop: threading.Event) -> None:
        changed, failures = self._changed[workspace_id], 0
        while not stop.is_set() and self._is_on(workspace_id):
            changed.wait(self._by_itself if not failures else self._pause(failures))
            self._gather(changed, stop)
            if stop.is_set():
                return
            try:
                good = self.exchange(workspace_id)
            except Exception:
                # A fault of ours must not end it for good; the others go on meanwhile.
                log.exception("the list could not be compared")
                good = False
            failures = 0 if good else failures + 1

    def _gather(self, changed: threading.Event, stop: threading.Event) -> None:
        """Until nothing has happened for a moment."""
        until = time.monotonic() + self._at_most
        while changed.is_set() and not stop.is_set() and time.monotonic() < until:
            changed.clear()
            stop.wait(self._quiet)
        changed.clear()

    def _listen(self, workspace_id: uuid.UUID, stop: threading.Event) -> None:
        failures = 0
        while not stop.is_set():
            here = self.tools.load(workspace_id)
            if here is None or here.state != "on":
                return
            try:
                with closing(here.link(self.tools.transport)) as link:
                    number, _ = link.read(here.kept.number, wait_seconds=self._wait)
            except LinkError:
                failures += 1
                if failures == 1:
                    self.poke(workspace_id)  # it finds out what is wrong, and writes it down
            except Exception:
                log.exception("the server could not be asked")
                failures += 1
            else:
                failures = 0
                if number == here.kept.number and here.reason is None:
                    continue
                self.poke(workspace_id)
            # Until the other thread has seen to it. A server that always has something new gets no more
            # attention than this.
            stop.wait(self._pause(max(failures, 1)))

    def _pause(self, failures: int) -> float:
        return min(self._again * 2 ** min(failures - 1, 10), self._by_itself)

    def _is_on(self, workspace_id: uuid.UUID) -> bool:
        with self.tools.factory() as session:
            return session.scalar(select(SyncHere.state).where(SyncHere.workspace_id == workspace_id)) == "on"

    # -------------------------------------------------------------- links that are shown

    def remember(self, invitation: Invitation) -> None:
        now = utcnow()
        self.invitations = {i.id: i for i in self.invitations.values() if i.expires_at > now}
        self.invitations[invitation.id] = invitation
