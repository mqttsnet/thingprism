"""One action per window, one window per directory.

A lock is a file held open and locked by the system, so it is let go however the program ends, and
it works between two copies of ThingPrism on one computer too. Nobody waits for a lock: a second
click finds it taken and is told so.
"""

import contextlib
import hashlib
import os
import sys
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
def held(folder: Path, name: str) -> Iterator[None]:
    """Hold the lock ``name`` or raise ``Busy`` at once."""
    file = folder / f"{hashlib.sha256(name.encode()).hexdigest()[:16]}.lock"
    fd = os.open(file, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            _take(fd)
        except OSError:
            raise Busy(name) from None
        yield
    finally:
        os.close(fd)
