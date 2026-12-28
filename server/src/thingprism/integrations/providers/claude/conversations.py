"""Earlier Claude Code conversations and what the running one is doing.

Every running Claude Code keeps a small record of itself (``sessions/<pid>.json``) with its
conversation and whether it is busy, idle or waiting for the user; it lives in the account's own
directory. Conversations are JSON-lines files below ``projects/``, one per conversation.
"""

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..base import Activity, Conversation, Doing, Homes, ToolCall
from ..common.files import read_json
from ..common.jsonl import newest_first
from ..common.processes import family

HEAD_BYTES = 128 * 1024
TAIL_BYTES = 64 * 1024
ACTIVITIES = {
    "busy": Activity.BUSY,
    "shell": Activity.BUSY,
    "idle": Activity.IDLE,
    "waiting": Activity.WAITING,
}


class ClaudeConversations:
    tells = frozenset({Activity.BUSY, Activity.IDLE, Activity.WAITING})

    def recent(self, call: ToolCall, limit: int) -> list[Conversation]:
        projects = call.homes.used / "projects"
        found: list[Conversation] = []
        for path, info in newest_first(projects, ("*/*.jsonl",)):
            conversation = _conversation(path, datetime.fromtimestamp(info.st_mtime, UTC))
            if conversation is not None:
                found.append(conversation)
            if len(found) >= limit:
                break
        return found

    def current(
        self, homes: Homes, *, pid: int, working_dir: Path, since: datetime, resumed: str | None
    ) -> Doing:
        for process in family(pid):
            record = read_json(homes.used / "sessions" / f"{process.pid}.json")
            if isinstance(record, dict) and record.get("pid") == process.pid:
                number = record.get("sessionId")
                return Doing(
                    conversation_id=number if isinstance(number, str) and number else resumed,
                    activity=ACTIVITIES.get(str(record.get("status")), Activity.UNKNOWN),
                )
        return Doing(conversation_id=resumed)


def _lines(data: bytes) -> Iterator[dict[str, Any]]:
    for raw in data.split(b"\n"):
        try:
            value = json.loads(raw)
        except ValueError:
            continue
        if isinstance(value, dict):
            yield value


def _conversation(path: Path, at: datetime) -> Conversation | None:
    """Title and folder of one conversation. None for files without a message of the user (a helper's
    own conversation, one that never got going)."""
    try:
        with path.open("rb") as handle:
            head = handle.read(HEAD_BYTES)
            size = handle.seek(0, 2)
            handle.seek(max(len(head), size - TAIL_BYTES))
            tail = handle.read()
    except OSError:
        return None
    project, first, named, summary, began = "", "", "", "", None
    for line in _lines(head + b"\n" + tail):
        if line.get("isSidechain"):
            return None
        project = project or str(line.get("cwd") or "")
        began = began or _moment(line.get("timestamp"))
        kind = line.get("type")
        if kind == "custom-title":
            named = str(line.get("customTitle") or named)
        elif kind == "ai-title":
            summary = str(line.get("aiTitle") or summary)
        elif kind == "summary":
            summary = str(line.get("summary") or summary)
        elif kind == "user" and not first and not line.get("isMeta"):
            first = _said(line.get("message"))
    title = " ".join((named or summary or first).split())
    if not title:
        return None
    return Conversation(id=path.stem, title=title[:120], project=project, began_at=began, updated_at=at)


def _moment(value: object) -> datetime | None:
    try:
        found = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return found if found.tzinfo is not None else found.replace(tzinfo=UTC)


def _said(message: object) -> str:
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, list):
        texts = [
            part.get("text") for part in content if isinstance(part, dict) and part.get("type") == "text"
        ]
        content = next((t for t in texts if isinstance(t, str)), "")
    # Commands and their output are noted as messages too; they start with a tag.
    return content if isinstance(content, str) and not content.lstrip().startswith("<") else ""
