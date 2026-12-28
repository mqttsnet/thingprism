"""Reading and writing the small files official programs keep, without ever leaving a half one."""

import contextlib
import hashlib
import json
import os
import stat
import tempfile
import time
from pathlib import Path
from typing import Any

RETRIES = 5
"""A virus scanner on Windows may hold a file for a moment after it was written."""


def read_json(path: Path) -> Any | None:
    """The content, or None when the file is missing, being written or not JSON."""
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError, RecursionError):
        return None


def write_atomic(path: Path, data: bytes, *, mode: int | None = None) -> None:
    """Replace a file as a whole: a reader sees the old content or the new, never a part.

    A link is followed, so the file it points to is replaced and the link stays. Without ``mode``
    the file keeps the permissions it has; a new one is readable by its owner only."""
    target = Path(os.path.realpath(path))
    if mode is None:
        try:
            mode = stat.S_IMODE(target.stat().st_mode)
        except OSError:
            mode = 0o600
    fd, name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tp")
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(name, mode)
        for attempt in range(RETRIES):
            try:
                os.replace(name, target)
                return
            except PermissionError:
                if attempt == RETRIES - 1:
                    raise
                time.sleep(0.1 * 2**attempt)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(name)
        raise


def write_json(path: Path, value: Any, *, mode: int | None = None) -> None:
    write_atomic(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode(), mode=mode)


def fingerprint(*parts: str | None) -> str | None:
    """A short, one-way name for an id, to compare accounts without keeping the id. None when there
    is nothing to go by."""
    if not any(parts):
        return None
    return hashlib.sha256("\0".join(p or "" for p in parts).encode()).hexdigest()[:32]


def masked(value: str | None) -> str | None:
    """``5b3f…a91c``: enough to recognise an installation id, not enough to use it."""
    if not value:
        return None
    plain = value.strip().replace("-", "")
    return f"{plain[:4]}…{plain[-4:]}" if len(plain) >= 12 else None
