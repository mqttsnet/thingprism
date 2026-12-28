"""Earlier Codex conversations and what the running one is doing.

The list comes from Codex itself. For a running window the conversation is the file it writes to
(``sessions/…/rollout-<time>-<id>.jsonl``); the end of that file says whether a step is going on.
Codex does not write down that it waits for an approval, so that shows as busy.
"""

import json
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..base import Activity, Conversation, Doing, Homes, ToolCall
from ..common.processes import open_files
from .app_server import AppServer, RpcError
from .errors import failed

ROLLOUT = re.compile(r"rollout-.*-([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.jsonl$")
TAIL_BYTES = 256 * 1024
STARTED = frozenset({"task_started", "turn_started"})
ENDED = frozenset({"task_complete", "turn_complete", "turn_aborted"})


class CodexConversations:
    tells = frozenset({Activity.BUSY, Activity.IDLE})

    def recent(self, call: ToolCall, limit: int) -> list[Conversation]:
        try:
            with AppServer(call) as server:
                answer = server.request("thread/list", {"limit": limit, "sortKey": "updated_at"})
        except RpcError as exc:
            raise failed(exc) from exc
        found = [_conversation(item) for item in answer.get("data") or [] if isinstance(item, dict)]
        return [c for c in found if c is not None]

    def current(
        self, homes: Homes, *, pid: int, working_dir: Path, since: datetime, resumed: str | None
    ) -> Doing:
        sessions = homes.used / "sessions"
        rollout = _newest(open_files(pid, sessions, ".jsonl"))
        if rollout is None:
            rollout = _by_id(sessions, resumed) if resumed else _only_new_one(sessions, working_dir, since)
        if rollout is None:
            return Doing(conversation_id=resumed)
        match = ROLLOUT.search(rollout.name)
        return Doing(conversation_id=match.group(1) if match else resumed, activity=activity(rollout))


def _conversation(item: dict[str, Any]) -> Conversation | None:
    number, at = item.get("id"), item.get("updatedAt") or item.get("createdAt")
    if not isinstance(number, str) or not isinstance(at, int | float):
        return None
    title = " ".join(str(item.get("name") or item.get("preview") or "").split())
    began = item.get("createdAt")
    return Conversation(
        id=number,
        title=title[:120],
        project=str(item.get("cwd") or ""),
        began_at=datetime.fromtimestamp(began, UTC) if isinstance(began, int | float) else None,
        updated_at=datetime.fromtimestamp(at, UTC),
    )


def _newest(paths: list[Path]) -> Path | None:
    known = [p for p in paths if ROLLOUT.search(p.name)]
    return max(known, key=lambda p: p.name, default=None)


def _by_id(sessions: Path, conversation: str) -> Path | None:
    if not re.fullmatch(r"[0-9a-f-]{36}", conversation):
        return None
    return next(iter(sessions.glob(f"*/*/*/rollout-*-{conversation}.jsonl")), None)


def _only_new_one(sessions: Path, working_dir: Path, since: datetime) -> Path | None:
    """The conversation begun in this folder since the start, if there is exactly one: with two
    windows opened in the same folder at the same moment, guessing could mix them up."""
    found = []
    for path in _changed_since(sessions, since):
        meta = _first(path)
        try:
            begun = datetime.fromisoformat(str(meta.get("timestamp")))
        except ValueError:
            continue
        if begun >= since and Path(str(meta.get("cwd"))) == working_dir:
            found.append(path)
    return found[0] if len(found) == 1 else None


def _changed_since(sessions: Path, since: datetime) -> Iterator[Path]:
    for path in sessions.glob("*/*/*/rollout-*.jsonl"):
        try:
            if path.stat().st_mtime >= since.timestamp() - 5:
                yield path
        except OSError:
            continue


def _first(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as handle:
            line = json.loads(handle.readline(TAIL_BYTES))
    except (OSError, ValueError):
        return {}
    payload = line.get("payload") if isinstance(line, dict) and line.get("type") == "session_meta" else None
    return payload if isinstance(payload, dict) else {}


def activity(rollout: Path) -> Activity:
    try:
        with rollout.open("rb") as handle:
            size = handle.seek(0, 2)
            handle.seek(max(0, size - TAIL_BYTES))
            lines = handle.read().split(b"\n")
    except OSError:
        return Activity.UNKNOWN
    for raw in reversed(lines):
        if b'"event_msg"' not in raw:
            continue
        try:
            kind = json.loads(raw)["payload"]["type"]
        except (ValueError, KeyError, TypeError):
            continue
        if kind in STARTED:
            return Activity.BUSY
        if kind in ENDED:
            return Activity.IDLE
    # A long step pushes its own start out of what was read.
    return Activity.BUSY if size > TAIL_BYTES else Activity.IDLE
