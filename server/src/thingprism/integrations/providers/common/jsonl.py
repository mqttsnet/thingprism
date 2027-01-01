"""Following the JSON-lines files tools write their conversations to, a little at a time.

For every file the cursor keeps how far it was read and a fingerprint of the bytes before that
point. A file that was rewritten or shortened no longer matches and is read again from its start;
a last line without its line break is still being written and is left for the next time. What a
vendor needs to remember per file (the conversation's id, its folder) travels in ``state``.

A tool may compress a file nobody has used for a while (``packed``). It is the same file then: the cursor
knows it by its plain name, and counts in what comes out of it.
"""

import contextlib
import hashlib
import json
import logging
import os
import time
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

from ..base import UsageBatch, UsageRecord
from . import packed

log = logging.getLogger("thingprism.runner")
MARK_BYTES = 256
CHUNK_BYTES = 4 * 1024 * 1024
OLDEST_DAYS = 45
"""A file nobody has touched for longer is not read at all until it changes again."""
LONGEST_LINE = 64 * 1024 * 1024
"""Of a compressed file, where a few bytes can become a line without an end."""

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
    for path in [p for p in found if packed.is_packed(p) and packed.plain(p) in found]:
        del found[path]  # the tool is going over from one to the other, and the plain one counts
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
        name = packed.plain(path).relative_to(root).as_posix()
        known = before.get(name)
        if known is None and info.st_mtime < too_old:
            continue
        if known is not None and _nothing_new(path, info, known):
            files[name] = known
            continue
        if len(records) >= limit:
            more = True
            if known is not None:
                files[name] = known
            continue
        reading = _read_packed if packed.is_packed(path) else _read
        entry, unfinished = reading(path, info, known, records, memory, limit, parse, wanted)
        files[name] = entry
        more = more or unfinished
    return UsageBatch(records=list(records.values()), cursor={"files": files, "memory": memory}, more=more)


def _nothing_new(path: Path, info: os.stat_result, known: Mapping[str, Any]) -> bool:
    if not packed.is_packed(path):
        return known["offset"] == info.st_size and known.get("mtime") == info.st_mtime
    if known.get("packed") == [info.st_size, info.st_mtime]:
        return True
    # It was read to its end before it was compressed, which leaves its time as it was.
    return known.get("mtime") == info.st_mtime and packed.size_inside(path) == known["offset"]


def _read_packed(
    path: Path,
    info: os.stat_result,
    known: Mapping[str, Any] | None,
    records: dict[str, UsageRecord],
    memory: dict[str, Any],
    limit: int,
    parse: Parse,
    wanted: Callable[[bytes], bool],
) -> tuple[dict[str, Any], bool]:
    """Like ``_read``, of a file that can only be read from its start. One that is damaged or far too large
    is left alone from then on, with what could be read of it."""
    offset, state = 0, dict[str, Any]()
    past, tail, ended = b"", b"", False
    try:
        with contextlib.ExitStack() as files:
            reader = files.enter_context(packed.opened(path))
            if known is not None and known["offset"]:
                before = _skip(reader, known["offset"])
                if before is not None and _mark(before) == known["mark"]:
                    offset, state, past = known["offset"], dict(known.get("state") or {}), before
                else:
                    reader = files.enter_context(packed.opened(path))
            while len(records) < limit:
                chunk = reader.read(CHUNK_BYTES)
                if not chunk:
                    ended = True
                    break
                lines = (tail + chunk).split(b"\n")
                tail = lines.pop()
                if len(tail) > LONGEST_LINE:
                    raise packed.TooLarge("a line without an end")
                for line in lines:
                    offset += len(line) + 1
                    past = (past + line + b"\n")[-MARK_BYTES:]
                    if wanted(line):
                        _take(line, state, memory, records, parse)
    except packed.Unreadable as exc:
        log.warning("%s is left out of the usage from here on: %s", path.name, exc)
        ended = True
    except OSError:  # the tool has just unpacked it again: next time
        return dict(known) if known else {"offset": 0, "mark": _mark(b""), "state": {}}, False
    entry: dict[str, Any] = {"offset": offset, "mark": _mark(past), "mtime": None, "state": state}
    if ended:
        entry |= {"mtime": info.st_mtime, "packed": [info.st_size, info.st_mtime]}
    return entry, not ended


def _skip(reader: packed.Reader, offset: int) -> bytes | None:
    """Pass over what was read before. Returns its last bytes, or None when there is not that much."""
    past, left = b"", offset
    while left:
        chunk = reader.read(min(left, CHUNK_BYTES))
        if not chunk:
            return None
        left -= len(chunk)
        past = (past + chunk)[-MARK_BYTES:]
    return past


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
