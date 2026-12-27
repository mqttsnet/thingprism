"""Earlier Kimi Code conversations, from the files its documentation describes.

``sessions/<folder>/<id>/state.json`` has the title and the last thing that was asked, and
``session_index.jsonl`` says in which folder a conversation was held. The conversation itself is not read.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

from ..base import Activity, Conversation, Doing, Homes, ToolCall
from ..common.files import read_json
from ..common.jsonl import newest_first
from ..common.processes import open_files

INDEX_BYTES = 8 * 1024 * 1024


class KimiConversations:
    tells: frozenset[Activity] = frozenset()

    def recent(self, call: ToolCall, limit: int) -> list[Conversation]:
        home = call.homes.used
        folders = _folders(home)
        found: list[Conversation] = []
        for path, info in newest_first(home / "sessions", ("*/*/state.json",)):
            state = read_json(path)
            if not isinstance(state, dict):
                continue
            title = " ".join(str(state.get("title") or state.get("lastPrompt") or "").split())
            if not title:
                continue
            found.append(
                Conversation(
                    id=path.parent.name[:128],
                    title=title[:120],
                    project=folders.get(path.parent.name, ""),
                    updated_at=datetime.fromtimestamp(info.st_mtime, UTC),
                )
            )
            if len(found) >= limit:
                break
        return found

    def current(
        self, homes: Homes, *, pid: int, working_dir: Path, since: datetime, resumed: str | None
    ) -> Doing:
        """The conversation whose files the program holds open. With none open, or several, it is not told
        apart from another window in the same folder, so only the one it was started with is named."""
        sessions = (homes.used / "sessions").resolve()
        parts = [p.resolve().relative_to(sessions).parts for p in open_files(pid, sessions, ".jsonl")]
        open_now = {part[1] for part in parts if len(part) > 2}
        return Doing(conversation_id=open_now.pop() if len(open_now) == 1 else resumed)


def _folders(home: Path) -> dict[str, str]:
    """Conversation -> the folder it was held in."""
    try:
        with (home / "session_index.jsonl").open("rb") as handle:
            size = handle.seek(0, 2)
            handle.seek(max(0, size - INDEX_BYTES))
            lines = handle.read().split(b"\n")
    except OSError:
        return {}
    found: dict[str, str] = {}
    for raw in lines:
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if isinstance(line, dict) and isinstance(line.get("workDir"), str):
            found[str(line.get("sessionId"))] = line["workDir"]
    return found
