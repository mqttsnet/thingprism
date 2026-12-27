"""One process per server this computer works for (``thingprism runner --connection``).

They run apart from each other and from the app's own server: what one of them learns, logs or breaks
stays there. A process that ends by itself is started again; when this one ends, however it ends, their
standard input closes and they end too. Windows stay open and are found again.
"""

import logging
import subprocess
import sys
import threading
import time

from thingprism.core.child_env import child_env

from .connections import Connection, Connections, ConnectionState

log = logging.getLogger("thingprism.runner")
LOOK_SECONDS = 2.0
AGAIN_SECONDS = 10.0
END_SECONDS = 10.0


def _program() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, "-m", "thingprism.cli"]


class Workers:
    def __init__(self, connections: Connections) -> None:
        self.connections = connections
        self._running: dict[str, subprocess.Popen[bytes]] = {}
        self._started: dict[str, float] = {}
        self._resting: set[str] = set()
        self._lock = threading.RLock()
        self._stop = threading.Event()

    def start(self) -> None:
        self._stop.clear()
        threading.Thread(target=self._run, name="servers", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            for running in self._running.values():  # all at once: they need a moment each
                _hang_up(running)
            for id in list(self._running):
                self._end(id)

    def begin(self, connection: Connection) -> None:
        """Right away instead of at the next look."""
        with self._lock:
            if not self._stop.is_set():
                self._start(connection.id)

    def rest(self, id: str) -> None:
        """End this one and leave it so until ``begin``: its connection is about to go."""
        with self._lock:
            self._resting.add(id)
            self._end(id)

    def state(self, id: str) -> ConnectionState:
        return self.connections.state(id)

    def look(self) -> None:
        with self._lock:
            if self._stop.is_set():
                return
            for connection in self.connections.all():
                running = self._running.get(connection.id)
                if running is not None and running.poll() is None:
                    continue
                if connection.id in self._resting or self.connections.state(connection.id).state == "ended":
                    continue
                if time.monotonic() - self._started.get(connection.id, -AGAIN_SECONDS) >= AGAIN_SECONDS:
                    self._start(connection.id)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.look()
            except Exception:
                log.exception("looking after the servers of this computer failed")
            self._stop.wait(LOOK_SECONDS)

    def _start(self, id: str) -> None:
        self._resting.discard(id)
        self._end(id)
        command = [*_program(), "runner", "--connection", id, "--dir", str(self.connections.root)]
        self._started[id] = time.monotonic()
        self._running[id] = subprocess.Popen(  # noqa: S603 - this very program, and an id we made
            [*command, "--exit-on-stdin-close"],
            env=child_env(),
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=None,  # what goes wrong before it is connected belongs into our own log
        )

    def _end(self, id: str) -> None:
        running = self._running.pop(id, None)
        if running is None:
            return
        _hang_up(running)
        try:
            running.wait(END_SECONDS)
        except subprocess.TimeoutExpired:
            running.kill()
            running.wait()


def _hang_up(running: subprocess.Popen[bytes]) -> None:
    if running.stdin is not None:
        running.stdin.close()
