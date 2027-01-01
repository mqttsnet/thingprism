"""Changing a file that belongs to somebody else.

The rules: only our own entry changes, the old file is kept as a backup, the new one replaces it as a
whole, and what another program wrote in the meantime is never lost. So the file is read again right
before it is replaced; when it is no longer the same, the change starts over from the new content.

A backup is for the user's own things. A key that we have put into such a file is no such thing, and would
lie there long after the file has forgotten it: so it is blanked in the backups of that file (``ours``). Only
what is surely ours: a key that stood there before, or that the user has put there since, may be nowhere else.
"""

import contextlib
import hashlib
import re
import threading
import time
from collections.abc import Callable, Collection, Iterator
from contextvars import ContextVar
from pathlib import Path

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
    ``leaving``: it takes away what we have put there. A version before this one may have put a key of our
    gateway there and not have noted it (``ours``)."""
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
                ours(path, backups, *(word for word in gone if word.startswith(GATEWAY_KEY)))
            elif (key := _putting.get()) is not None and key not in text:
                ours(path, backups, key)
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
GATEWAY_KEY = "tpg_"
"""How the keys of our own gateway begin (``modules/gateway/apps.py``): nobody else gives out such a one."""
_putting: ContextVar[str | None] = ContextVar("putting", default=None)


@contextlib.contextmanager
def putting(secret: str) -> Iterator[None]:
    """Whatever is changed meanwhile gets this key from us (``ours``)."""
    before = _putting.set(secret)
    try:
        yield
    finally:
        _putting.reset(before)


def ours(path: Path, backups: Path, *secrets: str) -> None:
    """Keys that we put into this file, or have put there: no backup of it has them from now on. They are
    known by their hash, so that this list is no place to find them either."""
    file, folder = backups / "switched" / "keys.json", _folder(path)
    everywhere = _noted(backups)
    known = everywhere.get(folder, [])
    new = [mark for secret in secrets if (mark := _mark(secret)) not in known]
    if not new:
        return
    try:
        file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        write_json(file, everywhere | {folder: [*known, *new][-MOST_KEYS:]}, mode=0o600)
        for old in (backups / folder).glob("*"):
            if old.is_file():
                data = old.read_bytes()
                if (clean := _without_ours(data, set(new))) != data:
                    write_atomic(old, clean, mode=0o600)
    except OSError:
        raise EditFailed("toolkit_no_backup") from None


def _mark(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _folder(path: Path) -> str:
    """Where the backups of a file are."""
    return f"{path.parent.name.strip('.') or 'home'}-{path.name.strip('.')}"


def _noted(backups: Path) -> dict[str, list[str]]:
    found = read_json(backups / "switched" / "keys.json")
    if not isinstance(found, dict):
        return {}
    return {
        str(folder): [mark for mark in marks if isinstance(mark, str)]
        for folder, marks in found.items()
        if isinstance(marks, list)
    }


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
    data = _without_ours(data, set(_noted(backups).get(_folder(path), [])))
    folder = backups / _folder(path)
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        write_atomic(
            folder / f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 10**9:09d}", data, mode=0o600
        )
        for old in sorted(folder.iterdir())[:-KEEP_BACKUPS]:
            old.unlink(missing_ok=True)
    except OSError:
        raise EditFailed("toolkit_no_backup") from None
