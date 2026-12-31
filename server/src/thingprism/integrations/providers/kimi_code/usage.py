"""Tokens of Kimi Code conversations, from its own ``wire.jsonl`` files.

Supports both generations of the CLI:
- Kimi Code (``KIMI_CODE_HOME``): ``usage.record`` lines with ``usageScope == "turn"`` (cumulative
  ``"session"`` lines are skipped so nothing is counted twice).
- Open-source ``kimi-cli`` (``KIMI_SHARE_DIR``): ``StatusUpdate`` (and nested ``SubagentEvent``) lines
  carrying ``token_usage`` and ``message_id``.

Project folders come from ``session_index.jsonl`` or ``kimi.json``. ``config.toml`` and ``credentials/``
are never read.
"""

import hashlib
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from thingprism.core.schemas import TokenCount

from ..base import UsageBatch, UsageRecord
from ..common.files import read_json
from ..common.jsonl import follow

FILES = (
    "sessions/*/*/wire.jsonl",
    "sessions/*/*/agents/*/wire.jsonl",
    "sessions/*/*/subagents/*/wire.jsonl",
)
INDEX_BYTES = 8 * 1024 * 1024


class KimiUsage:
    def read(self, home: Path, cursor: Mapping[str, Any], limit: int) -> UsageBatch:
        folders = _folders(home)
        work_dirs = _work_dirs(home)
        context = {"folders": folders, "work_dirs": work_dirs}
        # ``follow`` calls ``parse(line, state, memory)`` without the file path, so each file
        # is read with its session/workspace identity resolved up front.
        return _follow_with_paths(home, cursor, limit, context)


def _follow_with_paths(
    home: Path, cursor: Mapping[str, Any], limit: int, context: Mapping[str, dict[str, str]]
) -> UsageBatch:
    files_cursor: dict[str, Any] = dict(cursor.get("files") or {})
    memory: dict[str, Any] = dict(cursor.get("memory") or {})
    records: dict[str, UsageRecord] = {}
    more = False

    # Group by path relative to home so each file gets its own session_id, agent_id and folder.
    from ..common.jsonl import newest_first

    for path, _info in reversed(newest_first(home, FILES)):
        rel = path.relative_to(home).as_posix()
        workspace_key, session_id, agent_id = _path_parts(rel)
        folder = context["folders"].get(session_id) or context["work_dirs"].get(workspace_key)
        single_cursor = {"files": {rel: files_cursor[rel]} if rel in files_cursor else {}, "memory": memory}

        def _parse(
            line: dict[str, Any],
            state: dict[str, Any],
            mem: dict[str, Any],
            *,
            sid: str = session_id,
            aid: str = agent_id,
            cwd: str | None = folder,
        ) -> UsageRecord | None:
            return parse(line, state, mem, session_id=sid, agent_id=aid, project=cwd)

        remaining = limit - len(records)
        if remaining <= 0:
            more = True
            break
        batch = follow(
            home,
            (rel,),
            single_cursor,
            remaining,
            _parse,
            wanted=lambda raw: b'"usage.record"' in raw or b'"token_usage"' in raw,
        )
        files_cursor.update(batch.cursor.get("files") or {})
        memory = dict(batch.cursor.get("memory") or {})
        for record in batch.records:
            records.pop(record.external_id, None)
            records[record.external_id] = record
        if batch.more:
            more = True
            break

    return UsageBatch(
        records=list(records.values()),
        cursor={"files": files_cursor, "memory": memory},
        more=more,
    )


def parse(
    line: dict[str, Any],
    state: dict[str, Any],
    memory: dict[str, Any],
    *,
    session_id: str = "",
    agent_id: str = "main",
    project: str | None = None,
) -> UsageRecord | None:
    if line.get("type") == "usage.record":
        return _parse_usage_record(line, session_id=session_id, agent_id=agent_id, project=project)
    return _parse_status_update(line, session_id=session_id, agent_id=agent_id, project=project)


def _parse_usage_record(
    line: Mapping[str, Any], *, session_id: str, agent_id: str, project: str | None
) -> UsageRecord | None:
    if line.get("usageScope") != "turn":
        return None
    usage = line.get("usage")
    if not isinstance(usage, Mapping):
        return None
    tokens = _count_camel(usage)
    if tokens is None or tokens.total == 0:
        return None
    at_ms = line.get("time")
    if not isinstance(at_ms, int | float) or isinstance(at_ms, bool) or at_ms <= 0:
        return None
    try:
        at = datetime.fromtimestamp(at_ms / 1000, UTC)
    except (ValueError, OverflowError, OSError):
        return None
    model = line.get("model")
    external_id = _synthetic_id(session_id, agent_id, int(at_ms), tokens)
    return UsageRecord(
        external_id=external_id,
        at=at,
        model=model[:120] if isinstance(model, str) and model else None,
        conversation_id=session_id[:128] if session_id else None,
        project=project[:1024] if project else None,
        tokens=tokens,
        raw=_figures(usage),
    )


def _parse_status_update(
    line: Mapping[str, Any], *, session_id: str, agent_id: str, project: str | None
) -> UsageRecord | None:
    message = _unwrap(line.get("message"))
    if message is None or message.get("type") != "StatusUpdate":
        return None
    payload = message.get("payload")
    if not isinstance(payload, Mapping):
        return None
    usage = payload.get("token_usage")
    if not isinstance(usage, Mapping):
        return None
    tokens = _count_snake(usage)
    if tokens is None or tokens.total == 0:
        return None
    ts = line.get("timestamp")
    if not isinstance(ts, int | float) or isinstance(ts, bool) or ts <= 0:
        return None
    try:
        at = datetime.fromtimestamp(float(ts), UTC)
    except (ValueError, OverflowError, OSError):
        return None
    message_id = payload.get("message_id")
    external_id = (
        message_id[:200]
        if isinstance(message_id, str) and message_id
        else _synthetic_id(session_id, agent_id, int(ts * 1000), tokens)
    )
    return UsageRecord(
        external_id=external_id,
        at=at,
        model=None,
        conversation_id=session_id[:128] if session_id else None,
        project=project[:1024] if project else None,
        tokens=tokens,
        raw=_figures(usage),
    )


def _unwrap(message: Any) -> Mapping[str, Any] | None:
    depth = 0
    while isinstance(message, Mapping) and message.get("type") == "SubagentEvent" and depth < 8:
        payload = message.get("payload")
        if not isinstance(payload, Mapping):
            return None
        message = payload.get("event")
        depth += 1
    return message if isinstance(message, Mapping) else None


def _count_camel(usage: Mapping[str, Any]) -> TokenCount | None:
    try:
        return TokenCount.of(
            input=max(0, int(usage.get("inputOther") or 0)),
            cache_read=max(0, int(usage.get("inputCacheRead") or 0)),
            cache_write=max(0, int(usage.get("inputCacheCreation") or 0)),
            output=max(0, int(usage.get("output") or 0)),
            reasoning=None,
        )
    except (TypeError, ValueError):
        return None


def _count_snake(usage: Mapping[str, Any]) -> TokenCount | None:
    try:
        return TokenCount.of(
            input=max(0, int(usage.get("input_other") or 0)),
            cache_read=max(0, int(usage.get("input_cache_read") or 0)),
            cache_write=max(0, int(usage.get("input_cache_creation") or 0)),
            output=max(0, int(usage.get("output") or 0)),
            reasoning=None,
        )
    except (TypeError, ValueError):
        return None


def _synthetic_id(session_id: str, agent_id: str, at_ms: int, tokens: TokenCount) -> str:
    body = f"{tokens.input},{tokens.cache_read},{tokens.cache_write},{tokens.output}"
    digest = hashlib.sha256(body.encode()).hexdigest()[:16]
    return f"kimi:{session_id}:{agent_id}:{at_ms}:{digest}"[:200]


def _path_parts(rel: str) -> tuple[str, str, str]:
    parts = rel.split("/")
    workspace_key = parts[1] if len(parts) > 2 else ""
    session_id = parts[2] if len(parts) > 3 else ""
    agent_id = parts[4] if len(parts) > 5 else "main"
    return workspace_key, session_id, agent_id


def _folders(home: Path) -> dict[str, str]:
    """``session_index.jsonl``: ``sessionId -> workDir``."""
    try:
        with (home / "session_index.jsonl").open("rb") as handle:
            size = handle.seek(0, 2)
            handle.seek(max(0, size - INDEX_BYTES))
            data = handle.read()
    except OSError:
        return {}
    lines = data.splitlines()[1:] if size > INDEX_BYTES else data.splitlines()
    found: dict[str, str] = {}
    for raw in lines:
        try:
            row = json.loads(raw)
        except ValueError:
            continue
        if isinstance(row, Mapping):
            sid, folder = row.get("sessionId"), row.get("workDir")
            if isinstance(sid, str) and isinstance(folder, str) and sid and folder:
                found[sid] = folder
    return found


def _work_dirs(home: Path) -> dict[str, str]:
    """``kimi.json``: ``md5(work_dir.path) -> path`` for legacy ``kimi-cli`` sessions."""
    data = read_json(home / "kimi.json")
    if not isinstance(data, Mapping):
        return {}
    items = data.get("work_dirs")
    if not isinstance(items, list):
        return {}
    found: dict[str, str] = {}
    for item in items:
        if isinstance(item, Mapping) and isinstance(item.get("path"), str) and item["path"]:
            path = item["path"]
            found[hashlib.md5(path.encode(), usedforsecurity=False).hexdigest()] = path
    return found


def _figures(usage: Mapping[str, Any]) -> dict[str, Any]:
    return {str(k): v for k, v in usage.items() if isinstance(v, int | float) and not isinstance(v, bool)}
