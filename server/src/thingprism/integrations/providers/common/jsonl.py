"""Following the JSON-lines files tools write their conversations to, a little at a time.

For every file the cursor keeps how far it was read and a fingerprint of the bytes before that
point. A file that was rewritten or shortened no longer matches and is read again from its start;
a last line without its line break is still being written and is left for the next time. What a
vendor needs to remember per file (the conversation's id, its folder) travels in ``state``.
"""

import hashlib
import json
import os
import time
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

from ..base import UsageBatch, UsageRecord

MARK_BYTES = 256
CHUNK_BYTES = 4 * 1024 * 1024
OLDEST_DAYS = 45
"""A file nobody has touched for longer is not read at all until it changes again."""

Parse = Callable[[dict[str, Any], dict[str, Any], dict[str, Any]], UsageRecord | None]
"""``(line, state of this file, memory of all files) -> record``."""


def _mark(data: bytes) -> str:
    return hashlib.sha256(data[-MARK_BYTES:]).hexdigest()[:16]


def _still_same(handle: Any, offset: int, mark: str) -> bool:
    start = max(0, offset - MARK_BYTES)
    handle.seek(start)
    return _mark(handle.read(offset - start)) == mark


def newest_first(root: Path, patterns: Iterable[str]) -> list[tuple[Path, os.stat_result]]:
    found: dict[Path, os.stat_result] = {}
    for pattern in patterns:
        for path in root.glob(pattern):
            try:
                info = path.stat()
            except OSError:
                continue
            if path not in found and path.is_file():
                found[path] = info
    return sorted(found.items(), key=lambda item: (-item[1].st_mtime, str(item[0])))


def follow(
    root: Path,
    patterns: Iterable[str],
    cursor: Mapping[str, Any],
    limit: int,
    parse: Parse,
    *,
    wanted: Callable[[bytes], bool] = lambda _line: True,
    oldest_days: float = OLDEST_DAYS,
) -> UsageBatch:
    """The next records of all files below ``root``, oldest file first.

    ``wanted`` looks at the raw line, so that long lines without numbers are not even parsed."""
    files: dict[str, Any] = {}
    memory: dict[str, Any] = dict(cursor.get("memory") or {})
    before: Mapping[str, Any] = cursor.get("files") or {}
    records: dict[str, UsageRecord] = {}
    more = False
    too_old = time.time() - oldest_days * 86400
    for path, info in reversed(newest_first(root, patterns)):
        name = path.relative_to(root).as_posix()
        known = before.get(name)
        if known is None and info.st_mtime < too_old:
            continue
        if known is not None and known["offset"] == info.st_size and known.get("mtime") == info.st_mtime:
            files[name] = known
            continue
        if len(records) >= limit:
            more = True
            if known is not None:
                files[name] = known
            continue
        entry, unfinished = _read(path, info, known, records, memory, limit, parse, wanted)
        files[name] = entry
        more = more or unfinished
    return UsageBatch(records=list(records.values()), cursor={"files": files, "memory": memory}, more=more)


def _read(
    path: Path,
    info: os.stat_result,
    known: Mapping[str, Any] | None,
    records: dict[str, UsageRecord],
    memory: dict[str, Any],
    limit: int,
    parse: Parse,
    wanted: Callable[[bytes], bool],
) -> tuple[dict[str, Any], bool]:
    offset: int = 0
    state: dict[str, Any] = {}
    try:
        with path.open("rb") as handle:
            if (
                known is not None
                and known["offset"] <= info.st_size
                and _still_same(handle, known["offset"], known["mark"])
            ):
                offset, state = known["offset"], dict(known.get("state") or {})
            handle.seek(offset)
            tail = b""
            while len(records) < limit:
                chunk = handle.read(CHUNK_BYTES)
                if not chunk:
                    break
                lines = (tail + chunk).split(b"\n")
                tail = lines.pop()
                for line in lines:
                    offset += len(line) + 1
                    if wanted(line):
                        _take(line, state, memory, records, parse)
            size = handle.seek(0, os.SEEK_END)
            start = max(0, offset - MARK_BYTES)
            handle.seek(start)
            mark = _mark(handle.read(offset - start))
    except OSError:
        return dict(known) if known else {"offset": 0, "mark": _mark(b""), "state": {}}, False
    unfinished = offset + len(tail) < size
    entry = {"offset": offset, "mark": mark, "mtime": None if unfinished else info.st_mtime, "state": state}
    return entry, unfinished


def _take(
    line: bytes,
    state: dict[str, Any],
    memory: dict[str, Any],
    records: dict[str, UsageRecord],
    parse: Parse,
) -> None:
    try:
        value = json.loads(line)
    except (ValueError, RecursionError):
        return
    if not isinstance(value, dict):
        return
    record = parse(value, state, memory)
    if record is not None:
        # The same answer again (a streamed message is written several times): the last one counts.
        records.pop(record.external_id, None)
        records[record.external_id] = record
