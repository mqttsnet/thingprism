"""Tokens of Grok Build conversations, from its per-session ``usage.json`` files.

Supports both storage layouts under ``GROK_HOME``:
- Standard CLI: ``sessions/<urlencoded-cwd>/<session-id>/usage.json`` (and ``archived_sessions/...``)
- Agent host: ``agent-host/sessions/<session-id>/usage.json`` (and ``agent-host-daemon/sessions/...``)

In Grok Build, ``inputTokens`` includes ``cachedReadTokens`` and ``cacheCreationTokens``, and
``outputTokens`` includes ``reasoningTokens``. Forked sessions that copy a parent's ``usage.json`` are
deduplicated using the sibling ``meta.json`` fork creation timestamp when present.
"""

import time
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from thingprism.core.schemas import TokenCount

from ..base import UsageBatch, UsageRecord
from ..common.files import read_json
from ..common.jsonl import OLDEST_DAYS, newest_first

FILES = (
    "sessions/*/*/usage.json",
    "archived_sessions/*/*/usage.json",
    "agent-host/sessions/*/usage.json",
    "agent-host-daemon/sessions/*/usage.json",
)


class GrokUsage:
    def read(self, home: Path, cursor: Mapping[str, Any], limit: int) -> UsageBatch:
        files_cursor: dict[str, Any] = dict(cursor.get("files") or {})
        records: dict[str, UsageRecord] = {}
        more = False
        too_old = time.time() - OLDEST_DAYS * 86400

        for path, info in reversed(newest_first(home, FILES)):
            rel = path.relative_to(home).as_posix()
            known = files_cursor.get(rel)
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
            last_turn = int(known.get("last_turn") or 0) if isinstance(known, Mapping) else 0
            data = read_json(path)
            if not isinstance(data, Mapping):
                files_cursor[rel] = {"size": info.st_size, "mtime": info.st_mtime, "last_turn": last_turn}
                continue
            cwd, fork_cutoff = _session_meta(path, rel)
            new_last_turn, truncated = _parse_file(
                data,
                session_fallback=path.parent.name,
                cwd=cwd,
                fork_cutoff=fork_cutoff,
                last_turn=last_turn,
                records=records,
                limit=limit,
            )
            if truncated:
                more = True
                files_cursor[rel] = {"size": None, "mtime": None, "last_turn": new_last_turn}
            else:
                files_cursor[rel] = {
                    "size": info.st_size,
                    "mtime": info.st_mtime,
                    "last_turn": new_last_turn,
                }

        return UsageBatch(
            records=list(records.values()),
            cursor={"files": files_cursor},
            more=more,
        )


def _parse_file(
    data: Mapping[str, Any],
    *,
    session_fallback: str,
    cwd: str | None,
    fork_cutoff: datetime | None,
    last_turn: int,
    records: dict[str, UsageRecord],
    limit: int,
) -> tuple[int, bool]:
    session_id = str(data.get("sessionId") or session_fallback)
    turns = data.get("turns")
    if not isinstance(turns, list):
        return last_turn, False
    highest = last_turn
    for turn in turns:
        if not isinstance(turn, Mapping):
            continue
        number = turn.get("turnNumber")
        if not isinstance(number, int) or isinstance(number, bool) or number <= last_turn:
            continue
        if len(records) >= limit:
            return highest, True
        at = _timestamp(turn.get("endedAt") or data.get("updatedAt"))
        if at is None:
            continue
        if fork_cutoff is not None and at < fork_cutoff:
            highest = max(highest, number)
            continue
        emitted = _turn_records(session_id, number, at, cwd, turn)
        for rec in emitted:
            records[rec.external_id] = rec
        highest = max(highest, number)
    return highest, False


def _turn_records(
    session_id: str,
    turn_number: int,
    at: datetime,
    cwd: str | None,
    turn: Mapping[str, Any],
) -> list[UsageRecord]:
    by_model = turn.get("modelUsage")
    found: list[UsageRecord] = []
    if isinstance(by_model, Mapping) and by_model:
        for model_id, summary in by_model.items():
            if not isinstance(summary, Mapping):
                continue
            tokens = count(summary)
            if tokens is None or tokens.total == 0:
                continue
            found.append(
                UsageRecord(
                    external_id=f"grok:{session_id}:turn:{turn_number}:{model_id}"[:200],
                    at=at,
                    model=str(model_id)[:120] if model_id else None,
                    conversation_id=session_id[:128],
                    project=cwd[:1024] if cwd else None,
                    tokens=tokens,
                    raw=_figures(summary),
                )
            )
        if found:
            return found
    tokens = count(turn)
    if tokens is None or tokens.total == 0:
        return []
    primary = turn.get("primaryModelId")
    model = primary[:120] if isinstance(primary, str) and primary else None
    return [
        UsageRecord(
            external_id=f"grok:{session_id}:turn:{turn_number}:{model or 'default'}"[:200],
            at=at,
            model=model,
            conversation_id=session_id[:128],
            project=cwd[:1024] if cwd else None,
            tokens=tokens,
            raw=_figures(turn),
        )
    ]


def count(usage: Mapping[str, Any]) -> TokenCount | None:
    """``inputTokens`` includes ``cachedReadTokens`` and ``cacheCreationTokens``; ``outputTokens``
    already includes ``reasoningTokens``."""
    try:
        whole_in = max(0, int(usage.get("inputTokens") or 0))
        cache_read = max(0, int(usage.get("cachedReadTokens") or 0))
        cache_write = max(0, int(usage.get("cacheCreationTokens") or 0))
        output = max(0, int(usage.get("outputTokens") or 0))
        has_reasoning = "reasoningTokens" in usage and usage.get("reasoningTokens") is not None
        reasoning = max(0, int(usage.get("reasoningTokens") or 0))
        return TokenCount.of(
            input=max(0, whole_in - cache_read - cache_write),
            cache_read=cache_read,
            cache_write=cache_write,
            output=output,
            reasoning=reasoning if has_reasoning else None,
        )
    except (TypeError, ValueError):
        return None


def _session_meta(usage_path: Path, rel: str) -> tuple[str | None, datetime | None]:
    cwd: str | None = None
    fork_cutoff: datetime | None = None
    parts = rel.split("/")
    if parts[0] in ("sessions", "archived_sessions") and len(parts) >= 4:
        decoded = unquote(parts[1])
        if decoded:
            cwd = decoded
    for meta_name in ("meta.json", "summary.json"):
        meta = read_json(usage_path.parent / meta_name)
        if not isinstance(meta, Mapping):
            continue
        if cwd is None:
            for key in ("cwd", "directory", "workingDirectory"):
                val = meta.get(key)
                if isinstance(val, str) and val:
                    cwd = val
                    break
        is_fork = meta.get("forkedFrom") or meta.get("parentSessionId") or meta.get("grok-fork-created-at")
        if fork_cutoff is None and is_fork:
            raw_cutoff = meta.get("grok-fork-created-at") or meta.get("createdAtMs") or meta.get("createdAt")
            fork_cutoff = _timestamp(raw_cutoff)
    return cwd, fork_cutoff


def _timestamp(value: Any) -> datetime | None:
    if isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
        seconds = value / 1000 if value > 1e11 else float(value)
        try:
            return datetime.fromtimestamp(seconds, UTC)
        except (ValueError, OverflowError, OSError):
            return None
    if isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


def _figures(usage: Mapping[str, Any]) -> dict[str, Any]:
    keys = (
        "inputTokens",
        "outputTokens",
        "cachedReadTokens",
        "cacheCreationTokens",
        "reasoningTokens",
        "totalTokens",
        "modelCalls",
    )
    return {
        k: usage[k]
        for k in keys
        if k in usage and isinstance(usage[k], int | float) and not isinstance(usage[k], bool)
    }
