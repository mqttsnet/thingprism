"""A Kimi Code conversation lives in ``sessions/<workspace>/<id>/``.

Moving it to another computer collects every regular file in that folder (``state.json``,
``wire.jsonl``, ``agents/*/wire.jsonl``, ``context.jsonl``…) and places them under
``sessions/<md5(working_dir)>/<id>/`` on the destination computer.
"""

import hashlib
import os
import re
from collections.abc import Mapping
from pathlib import Path

from ..base import ToolFailed
from ..common.carried import set_aside, write_all
from ..reasons import reason

NUMBER = re.compile(r"[0-9A-Za-z._-]{4,128}")
PART = re.compile(r"(?:[A-Za-z0-9._-]+/){0,4}[A-Za-z0-9._-]+")


class KimiMoving:
    def find(self, home: Path, conversation: str) -> dict[str, Path]:
        if not NUMBER.fullmatch(conversation):
            return {}
        folder = _find_folder(home, conversation)
        if folder is None:
            return {}
        found: dict[str, Path] = {}
        for root, _dirs, names in os.walk(folder):
            for name in names:
                path = Path(root, name)
                if not path.is_symlink():
                    found[path.relative_to(folder).as_posix()] = path
        return found

    def place(self, home: Path, conversation: str, files: Mapping[str, bytes], working_dir: Path) -> None:
        if not files or not NUMBER.fullmatch(conversation):
            raise ToolFailed(reason("conversation_not_opened"))
        real = os.path.realpath(working_dir)
        workspace_hash = hashlib.md5(real.encode(), usedforsecurity=False).hexdigest()
        target = home / "sessions" / workspace_hash / conversation
        goals: dict[Path, bytes] = {}
        for name, content in files.items():
            if not PART.fullmatch(name) or ".." in name.split("/"):
                raise ToolFailed(reason("conversation_not_opened"))
            goals[target / name] = content
        write_all(goals)

    def put_away(self, home: Path, conversation: str) -> None:
        folder = _find_folder(home, conversation)
        if folder is not None:
            set_aside(folder)


def _find_folder(home: Path, conversation: str) -> Path | None:
    if not NUMBER.fullmatch(conversation):
        return None
    sessions = home / "sessions"
    if not sessions.is_dir():
        return None
    for path in sessions.glob(f"*/{conversation}"):
        if path.is_dir() and not path.is_symlink():
            return path
    return None
