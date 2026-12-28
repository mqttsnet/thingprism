"""The data folder's lock: a running server holds it shared, a restore holds it alone.

``thingprism restore`` replaces the database and the files in the data folder. Doing that under a
running server would leave the server writing to files that are no longer there, so the server
holds ``<data folder>/server.lock`` for as long as it runs and a restore refuses to start while
anyone holds it. A server started during a restore waits for it to finish.

Windows has no ``flock``. There the desktop app runs one copy at a time, and the restore
instructions say to quit it first.
"""

import contextlib
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import IO

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None

log = logging.getLogger(__name__)

LOCK_FILE = "server.lock"


class DataInUse(RuntimeError):
    """A server (or another restore) is using the data folder."""


def hold_shared(data_dir: Path) -> IO[str] | None:
    """Hold the lock shared until the returned file is closed or the process ends."""
    if fcntl is None:  # pragma: no cover - Windows
        return None
    data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    file = (data_dir / LOCK_FILE).open("a+")
    try:
        fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        log.warning("A backup is being restored into %s; waiting for it to finish", data_dir)
        fcntl.flock(file, fcntl.LOCK_SH)
    return file


@contextlib.contextmanager
def exclusive(data_dir: Path) -> Iterator[None]:
    """Hold the lock alone. Raises ``DataInUse`` at once when a server holds it."""
    if fcntl is None:  # pragma: no cover - Windows
        yield
        return
    data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (data_dir / LOCK_FILE).open("a+") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise DataInUse(str(data_dir)) from None
        try:
            yield
        finally:
            fcntl.flock(file, fcntl.LOCK_UN)
