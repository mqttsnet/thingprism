"""Changing a file that belongs to somebody else.

The rules: only our own entry changes, the old file is kept as a backup, the new one replaces it as a
whole, and what another program wrote in the meantime is never lost. So the file is read again right
before it is replaced; when it is no longer the same, the change starts over from the new content.

A backup is for the user's own things. A key that we have put into such a file is no such thing, and would
lie there long after the file has forgotten it: so it is blanked in every backup (``ours``).
"""

import hashlib
import re
import threading
import time
from collections.abc import Callable, Collection
from pathlib import Path

from thingprism.core.redact import redact
from thingprism.integrations.providers.common.files import read_json, write_atomic, write_json

KEEP_BACKUPS = 20
"""Per file. The oldest go first."""
ATTEMPTS = 5

_lock = threading.Lock()


class EditFailed(Exception):
    """The file was left as it was. ``code`` is a registered reason."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def change(path: Path, edit: Callable[[str], str], backups: Path, *, leaving: bool = False) -> bool:
    """Apply ``edit`` to the text of ``path``. Returns whether anything changed; raises ``EditFailed``.
    ``leaving``: it takes away what is ours and nothing else, so a key that is gone then was ours. A
    version before this one may have put it there and not have told (``ours``)."""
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
            if leaving:
                gone = set(WORD.findall(text)) - set(WORD.findall(after))
                ours(backups, *(word for word in gone if redact(word) != word))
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


WORD = re.compile(r"""[^\s"']{8,}""")
"""What a key can be in a settings file: it stands in quotation marks."""
BLANK = "removed-by-thingprism"
MOST_KEYS = 200
STAMP = re.compile(r"\d{8}-\d{6}-\d{9}")
"""The name of a backup of a file. The skills that were taken away are kept beside them as they were."""


def ours(backups: Path, *secrets: str) -> None:
    """Keys that we put into files of the user, or have put there: no backup has them from now on. They are
    known by their hash, so that this list is no place to find them either."""
    file = backups / "switched" / "keys.json"
    known = _known(backups)
    new = [mark for secret in secrets if (mark := _mark(secret)) not in known]
    if not new:
        return
    try:
        file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        write_json(file, [*known, *new][-MOST_KEYS:], mode=0o600)
        for old in backups.glob("*/*"):
            if STAMP.fullmatch(old.name) and old.is_file():
                data = old.read_bytes()
                if (clean := _without_ours(data, set(new))) != data:
                    write_atomic(old, clean, mode=0o600)
    except OSError:
        raise EditFailed("toolkit_no_backup") from None


def _mark(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _known(backups: Path) -> list[str]:
    found = read_json(backups / "switched" / "keys.json")
    return [mark for mark in found if isinstance(mark, str)] if isinstance(found, list) else []


def _without_ours(data: bytes, marks: Collection[str]) -> bytes:
    if not marks:
        return data
    try:
        text = data.decode()
    except ValueError:
        return data
    return WORD.sub(lambda word: BLANK if _mark(word.group()) in marks else word.group(), text).encode()


def back_up(path: Path, data: bytes, backups: Path) -> None:
    """Keep the old content, readable by the user only: such files can hold keys."""
    data = _without_ours(data, set(_known(backups)))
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
