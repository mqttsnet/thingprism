"""Changing a file that belongs to somebody else.

The rules: only our own entry changes, the old file is kept as a backup, the new one replaces it as a
whole, and what another program wrote in the meantime is never lost. So the file is read again right
before it is replaced; when it is no longer the same, the change starts over from the new content.
"""

import threading
import time
from collections.abc import Callable
from pathlib import Path

from thingprism.integrations.providers.common.files import write_atomic

KEEP_BACKUPS = 20
"""Per file. The oldest go first."""
ATTEMPTS = 5

_lock = threading.Lock()


class EditFailed(Exception):
    """The file was left as it was. ``code`` is a registered reason."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def change(path: Path, edit: Callable[[str], str], backups: Path) -> bool:
    """Apply ``edit`` to the text of ``path``. Returns whether anything changed; raises ``EditFailed``."""
    with _lock:
        for _ in range(ATTEMPTS):
            before = _read(path)
            try:
                text = before.decode("utf-8-sig")
                after = edit(text)
            except (ValueError, RecursionError):
                raise EditFailed("toolkit_file_unreadable") from None
            if after == text:
                return False
            data = (b"\xef\xbb\xbf" if before.startswith(b"\xef\xbb\xbf") else b"") + after.encode()
            if before:
                back_up(path, before, backups)
            if _read(path) != before:
                time.sleep(0.05)
                continue
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                write_atomic(path, data)
            except OSError:
                raise EditFailed("toolkit_file_not_written") from None
            return True
    raise EditFailed("toolkit_file_busy")


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return b""
    except OSError:
        raise EditFailed("toolkit_file_unreadable") from None


def back_up(path: Path, data: bytes, backups: Path) -> None:
    """Keep the old content, readable by the user only: such files can hold keys."""
    folder = backups / f"{path.parent.name.strip('.') or 'home'}-{path.name.strip('.')}"
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        write_atomic(
            folder / f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 10**9:09d}", data, mode=0o600
        )
        for old in sorted(folder.iterdir())[:-KEEP_BACKUPS]:
            old.unlink(missing_ok=True)
    except OSError:
        raise EditFailed("toolkit_no_backup") from None
