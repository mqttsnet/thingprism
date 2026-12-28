"""Whose connection is this? For a relay in front of a browser, which cannot send a password.

A browser started with ``--proxy-server`` signs in to no proxy, so without anything else every program
on the computer could go out through the account's proxy while the window is open. The system knows
which process holds the other end of a connection on this machine; the relay lets in only the program
it was started for and what that program has started (a browser's network lives in a helper process).

That keeps out programs which try every local port. It is no wall against one that already acts as this
user: such a program can read the user's files anyway.

Tried with a real browser on macOS 27 (Chrome 159). Not tried on Windows and Linux, nor with Edge; where
the system does not tell whose a connection is, ``can_tell`` says so and no window is opened.
"""

import contextlib
import socket
import threading

import psutil

ADOPT_SECONDS = 15.0
"""The relay is there first. A connection that comes before we were told whose it is waits this long."""
SAME_START = 1.0
"""The same process, as far as the clocks of the system agree."""


class Family:
    """One program and its helpers. Safe to use from any thread."""

    def __init__(self) -> None:
        self._known: dict[int, float] = {}
        """Process numbers with their start: a number is given to another program later."""
        self._told = threading.Event()
        self._lock = threading.Lock()

    def adopt(self, pid: int, started: float | None = None) -> None:
        """``started``: seconds since 1970, if the caller knows it. Raises ``LookupError`` when there is
        no such process, or when the number belongs to another one by now."""
        begun = _started(pid)
        if begun is None or (started is not None and abs(begun - started) > SAME_START):
            raise LookupError(f"process {pid} is not running")
        with self._lock:
            self._known[pid] = begun
        self._told.set()

    def owns(self, port: int, relay: int, *, wait: float = ADOPT_SECONDS) -> bool:
        """Whether a connection from local ``port`` to our ``relay`` port is this program's. ``False``
        also when the system does not tell: then nobody can be let in."""
        if not self._told.wait(wait):
            return False
        with self._lock:
            # The helper that asked last asks next, too; only a new one needs a look at all of them.
            for pid in reversed(list(self._known)):
                if self._has(pid, port, relay):
                    self._known[pid] = self._known.pop(pid)
                    return True
            before = set(self._known)
            self._find_helpers()
            return any(self._has(pid, port, relay) for pid in self._known.keys() - before)

    def _has(self, pid: int, port: int, relay: int) -> bool:
        if not self._is_same(pid):
            return False
        with contextlib.suppress(psutil.Error, OSError):
            for link in psutil.Process(pid).net_connections(kind="tcp"):
                if link.laddr and link.raddr and (link.laddr.port, link.raddr.port) == (port, relay):
                    return True
        return False

    def _is_same(self, pid: int) -> bool:
        begun = _started(pid)
        return begun is not None and abs(begun - self._known[pid]) <= SAME_START

    def _find_helpers(self) -> None:
        for pid in list(self._known):
            if not self._is_same(pid):
                del self._known[pid]
                continue
            with contextlib.suppress(psutil.Error, OSError):
                for helper in psutil.Process(pid).children(recursive=True):
                    with contextlib.suppress(psutil.Error):
                        self._known.setdefault(helper.pid, helper.create_time())


def _started(pid: int) -> float | None:
    try:
        return psutil.Process(pid).create_time()
    except (psutil.Error, OSError, ValueError):
        return None


def can_tell() -> bool:
    """Whether this system says who holds a connection, tried with one of our own. Where it does not, a
    relay with a family would let nobody in, and the caller should say so before it opens a window."""
    family = Family()
    with (
        contextlib.suppress(OSError, LookupError),
        socket.create_server(("127.0.0.1", 0)) as server,
        socket.create_connection(server.getsockname(), timeout=2) as link,
    ):
        family.adopt(psutil.Process().pid)
        return family.owns(link.getsockname()[1], server.getsockname()[1])
    return False
