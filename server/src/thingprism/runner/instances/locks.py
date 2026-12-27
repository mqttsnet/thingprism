"""One action per window, one window per directory.

A lock is a file held open and locked by the system, so it is let go however the program ends, and
it works between two copies of ThingPrism on one computer too. A second click does not wait: it finds
the lock taken and is told so. ``wait`` is for what is over in a moment and nobody asked for.
"""

import contextlib
import hashlib
import os
import sys
import time
from collections.abc import Iterator
from pathlib import Path


class Busy(Exception):
    """Someone else holds it."""


def _take(fd: int) -> None:
    if sys.platform == "win32":
        import msvcrt

        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextlib.contextmanager
def held(folder: Path, name: str, *, wait: float = 0.0) -> Iterator[None]:
    """Hold the lock ``name``, or raise ``Busy`` when it is still taken after ``wait`` seconds."""
    file = folder / f"{hashlib.sha256(name.encode()).hexdigest()[:16]}.lock"
    fd = os.open(file, os.O_RDWR | os.O_CREAT, 0o600)
    deadline = time.monotonic() + wait
    try:
        while True:
            try:
                _take(fd)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise Busy(name) from None
            time.sleep(0.02)
        yield
    finally:
        os.close(fd)
