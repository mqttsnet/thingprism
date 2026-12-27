"""Earlier Copilot sessions, from the files its SDK documents.

``session-state/<id>/events.jsonl`` has one event per line: ``user.message`` with what was asked, and
``session.context_changed`` with the folder. The title Copilot shows is only told to a running interface, so
the first question stands for it. Nothing behind that question is read.
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..base import Activity, Conversation, Doing, Homes, ToolCall
from ..common.jsonl import newest_first

SEARCHED_BYTES = 512 * 1024
"""How far into a session the first question is looked for."""


class CopilotConversations:
    tells: frozenset[Activity] = frozenset()

    def recent(self, call: ToolCall, limit: int) -> list[Conversation]:
        found: list[Conversation] = []
        for path, info in newest_first(call.homes.used / "session-state", ("*/events.jsonl",)):
            title, folder = _beginning(path)
            if not title:
                continue
            found.append(
                Conversation(
                    id=path.parent.name[:128],
                    title=title[:120],
                    project=folder,
                    updated_at=datetime.fromtimestamp(info.st_mtime, UTC),
                )
            )
            if len(found) >= limit:
                break
        return found

    def current(
        self, homes: Homes, *, pid: int, working_dir: Path, since: datetime, resumed: str | None
    ) -> Doing:
        """Only the session it was started with: which one a running window writes to is not documented."""
        return Doing(conversation_id=resumed)


def _beginning(path: Path) -> tuple[str, str]:
    """``(first question, folder)``; empty where it is not said."""
    folder = ""
    try:
        with path.open("rb") as handle:
            lines = handle.read(SEARCHED_BYTES).split(b"\n")
    except OSError:
        return "", ""
    for raw in lines:
        kind, data = _event(raw)
        if kind == "session.context_changed" and isinstance(data.get("cwd"), str):
            folder = data["cwd"]
        elif kind == "user.message" and isinstance(data.get("content"), str):
            question = " ".join(data["content"].split())
            if question:
                return question, folder
    return "", folder


def _event(raw: bytes) -> tuple[str, dict[str, Any]]:
    try:
        line = json.loads(raw)
    except (ValueError, RecursionError):
        return "", {}
    data = line.get("data") if isinstance(line, dict) else None
    return (str(line.get("type")), data) if isinstance(data, dict) else ("", {})
