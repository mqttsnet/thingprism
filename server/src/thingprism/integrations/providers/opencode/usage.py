"""Tokens of OpenCode conversations, from its own SQLite database or earlier JSON files.

OpenCode stores tokens on each completed assistant or compaction message in ``opencode.db`` (v2
``session_message`` + ``session_v2``, or v1 ``message`` + ``session``), and older versions wrote one JSON
file per message under ``storage/message/<session>/<message>.json``. Only session and message tables are
ever queried: ``opencode.db`` also holds credentials, which are never touched.

OpenCode's ``tokens.output`` excludes ``tokens.reasoning`` (visible output only), whereas ThingPrism's
``TokenCount.output`` includes reasoning, so the two are added together here.
"""

import json
import sqlite3
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from thingprism.core.schemas import TokenCount

from ..base import UsageBatch, UsageRecord
from ..common.files import read_json
from ..common.jsonl import OLDEST_DAYS, newest_first

V2_QUERY = """
SELECT
    m.id,
    m.session_id,
    m.type,
    m.time_created,
    m.time_updated,
    s.directory,
    m.data
FROM session_message AS m
JOIN session_v2 AS s ON s.id = m.session_id
WHERE m.type IN ('assistant', 'compaction')
  AND json_extract(m.data, '$.tokens') IS NOT NULL
  AND (s.fork_session_id IS NULL OR m.time_created >= s.time_created)
  AND (m.time_updated > ? OR (m.time_updated = ? AND m.id > ?))
ORDER BY m.time_updated ASC, m.id ASC
LIMIT ?
"""

V1_QUERY = """
SELECT
    m.id,
    m.session_id,
    m.time_created,
    m.time_updated,
    s.directory,
    m.data
FROM message AS m
JOIN session AS s ON s.id = m.session_id
WHERE json_extract(m.data, '$.tokens') IS NOT NULL
  AND (m.time_updated > ? OR (m.time_updated = ? AND m.id > ?))
ORDER BY m.time_updated ASC, m.id ASC
LIMIT ?
"""


class OpenCodeUsage:
    def read(self, home: Path, cursor: Mapping[str, Any], limit: int) -> UsageBatch:
        data_dir = _data_dir(home)
        if data_dir is None:
            return UsageBatch(records=[], cursor=dict(cursor), more=False)
        records: dict[str, UsageRecord] = {}
        db_cursor = dict(cursor.get("dbs") or {})
        file_cursor = dict(cursor.get("files") or {})
        more = False

        for db_path in _databases(data_dir):
            key = db_path.name
            state = dict(db_cursor.get(key) or {})
            more_db = _read_db(db_path, state, records, limit)
            db_cursor[key] = state
            more = more or more_db
            if len(records) >= limit:
                break

        if len(records) < limit:
            more_files = _read_legacy_files(data_dir, file_cursor, records, limit)
            more = more or more_files

        return UsageBatch(
            records=list(records.values()),
            cursor={"dbs": db_cursor, "files": file_cursor},
            more=more,
        )


def _data_dir(home: Path) -> Path | None:
    """Managed accounts set ``XDG_DATA_HOME = home`` so OpenCode writes under ``home/opencode``;
    the user's own directory is already ``.../opencode``."""
    for candidate in (home / "opencode", home):
        if _databases(candidate) or (candidate / "storage" / "message").is_dir():
            return candidate
    return None


def _databases(data_dir: Path) -> list[Path]:
    if not data_dir.is_dir():
        return []
    found: list[Path] = []
    primary = data_dir / "opencode.db"
    if primary.is_file():
        found.append(primary)
    for path in sorted(data_dir.glob("opencode-*.db")):
        if path.is_file() and path != primary:
            found.append(path)
    return found


def _read_db(db_path: Path, state: dict[str, Any], records: dict[str, UsageRecord], limit: int) -> bool:
    uri = f"file:{quote(str(db_path))}?mode=ro"
    more = False
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    except sqlite3.Error:
        return False
    try:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            if isinstance(row[0], str)
        }
        if {"session_message", "session_v2"} <= tables and len(records) < limit:
            more = _query_v2(conn, state, records, limit) or more
        if {"message", "session"} <= tables and len(records) < limit:
            more = _query_v1(conn, state, records, limit) or more
    except sqlite3.Error:
        return False
    finally:
        conn.close()
    return more


def _query_v2(
    conn: sqlite3.Connection, state: dict[str, Any], records: dict[str, UsageRecord], limit: int
) -> bool:
    mark = dict(state.get("v2") or {})
    since_updated = int(mark.get("time_updated") or 0)
    since_id = str(mark.get("id") or "")
    remaining = max(1, limit - len(records))
    rows = conn.execute(V2_QUERY, (since_updated, since_updated, since_id, remaining + 1)).fetchall()
    has_more = len(rows) > remaining
    for msg_id, session_id, kind, time_created, time_updated, directory, raw_data in rows[:remaining]:
        since_updated, since_id = int(time_updated), str(msg_id)
        data = _json(raw_data)
        if data is None:
            continue
        if kind == "compaction" and data.get("status") != "completed":
            continue
        record = _record_from_data(
            msg_id=str(msg_id),
            session_id=str(session_id),
            time_created=time_created,
            directory=directory if isinstance(directory, str) else None,
            data=data,
        )
        if record is not None:
            records[record.external_id] = record
    state["v2"] = {"time_updated": since_updated, "id": since_id}
    return has_more


def _query_v1(
    conn: sqlite3.Connection, state: dict[str, Any], records: dict[str, UsageRecord], limit: int
) -> bool:
    mark = dict(state.get("v1") or {})
    since_updated = int(mark.get("time_updated") or 0)
    since_id = str(mark.get("id") or "")
    remaining = max(1, limit - len(records))
    rows = conn.execute(V1_QUERY, (since_updated, since_updated, since_id, remaining + 1)).fetchall()
    has_more = len(rows) > remaining
    for msg_id, session_id, time_created, time_updated, directory, raw_data in rows[:remaining]:
        since_updated, since_id = int(time_updated), str(msg_id)
        if str(msg_id) in records:
            continue
        data = _json(raw_data)
        if data is None:
            continue
        role = data.get("role")
        if role is not None and role != "assistant":
            continue
        record = _record_from_data(
            msg_id=str(msg_id),
            session_id=str(session_id),
            time_created=time_created,
            directory=directory if isinstance(directory, str) else None,
            data=data,
        )
        if record is not None:
            records[record.external_id] = record
    state["v1"] = {"time_updated": since_updated, "id": since_id}
    return has_more


def _read_legacy_files(
    data_dir: Path, file_cursor: dict[str, Any], records: dict[str, UsageRecord], limit: int
) -> bool:
    root = data_dir / "storage" / "message"
    if not root.is_dir():
        return False
    sessions = _legacy_sessions(data_dir / "storage" / "session")
    too_old = time.time() - OLDEST_DAYS * 86400
    more = False
    for path, info in reversed(newest_first(root, ("*/*.json",))):
        name = path.relative_to(root).as_posix()
        known = file_cursor.get(name)
        if known is None and info.st_mtime < too_old:
            continue
        if (
            isinstance(known, Mapping)
            and known.get("size") == info.st_size
            and known.get("mtime") == info.st_mtime
        ):
            continue
        if len(records) >= limit:
            more = True
            continue
        data = read_json(path)
        file_cursor[name] = {"size": info.st_size, "mtime": info.st_mtime}
        if not isinstance(data, Mapping):
            continue
        role = data.get("role")
        if role is not None and role != "assistant":
            continue
        msg_id = str(data.get("id") or path.stem)
        if msg_id in records:
            continue
        session_id = str(data.get("sessionID") or path.parent.name)
        time_obj = data.get("time")
        time_created = time_obj.get("created") if isinstance(time_obj, Mapping) else None
        record = _record_from_data(
            msg_id=msg_id,
            session_id=session_id,
            time_created=time_created,
            directory=sessions.get(session_id),
            data=data,
        )
        if record is not None:
            records[record.external_id] = record
    return more


def _legacy_sessions(root: Path) -> dict[str, str]:
    if not root.is_dir():
        return {}
    found: dict[str, str] = {}
    for path, _info in newest_first(root, ("*/*.json",)):
        data = read_json(path)
        if isinstance(data, Mapping) and isinstance(data.get("directory"), str):
            found[str(data.get("id") or path.stem)] = data["directory"]
    return found


def _record_from_data(
    *,
    msg_id: str,
    session_id: str,
    time_created: Any,
    directory: str | None,
    data: Mapping[str, Any],
) -> UsageRecord | None:
    raw_tokens = data.get("tokens")
    if not isinstance(raw_tokens, Mapping):
        return None
    tokens = count(raw_tokens)
    if tokens is None or tokens.total == 0:
        return None
    at = _timestamp(data.get("time"), time_created)
    if at is None:
        return None
    return UsageRecord(
        external_id=msg_id[:200],
        at=at,
        model=_model(data),
        conversation_id=session_id[:128] if session_id else None,
        project=directory[:1024] if directory else None,
        tokens=tokens,
        raw=_figures(raw_tokens),
    )


def count(usage: Mapping[str, Any]) -> TokenCount | None:
    """OpenCode stores visible output separately from reasoning; ThingPrism's output includes reasoning."""
    try:
        raw_cache = usage.get("cache")
        cache: Mapping[str, Any] = raw_cache if isinstance(raw_cache, Mapping) else {}
        visible_output = int(usage.get("output") or 0)
        has_reasoning = "reasoning" in usage and usage.get("reasoning") is not None
        reasoning = int(usage.get("reasoning") or 0)
        return TokenCount.of(
            input=max(0, int(usage.get("input") or 0)),
            cache_read=max(0, int(cache.get("read") or 0)),
            cache_write=max(0, int(cache.get("write") or 0)),
            output=max(0, visible_output + reasoning),
            reasoning=max(0, reasoning) if has_reasoning else None,
        )
    except (TypeError, ValueError):
        return None


def _model(data: Mapping[str, Any]) -> str | None:
    nested = data.get("model")
    if isinstance(nested, Mapping) and isinstance(nested.get("id"), str) and nested["id"]:
        return nested["id"][:120]
    for key in ("modelID", "modelId"):
        value = data.get(key)
        if isinstance(value, str) and value:
            return value[:120]
    return None


def _timestamp(time_obj: Any, fallback_ms: Any) -> datetime | None:
    value = None
    if isinstance(time_obj, Mapping):
        value = time_obj.get("completed") or time_obj.get("created")
    if value is None:
        value = fallback_ms
    if isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
        seconds = value / 1000 if value > 1e11 else float(value)
        try:
            return datetime.fromtimestamp(seconds, UTC)
        except (ValueError, OverflowError, OSError):
            return None
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
        except ValueError:
            return None
    return None


def _json(text: Any) -> Mapping[str, Any] | None:
    if not isinstance(text, str):
        return None
    try:
        parsed = json.loads(text)
    except (ValueError, RecursionError):
        return None
    return parsed if isinstance(parsed, Mapping) else None


def _figures(usage: Mapping[str, Any]) -> dict[str, Any]:
    kept: dict[str, Any] = {}
    for name, value in usage.items():
        if isinstance(value, Mapping):
            kept[name] = _figures(value)
        elif isinstance(value, int | float) and not isinstance(value, bool):
            kept[name] = value
    return kept
