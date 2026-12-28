"""A Codex conversation is one file, ``sessions/<year>/<month>/<day>/rollout-<when>-<id>.jsonl``, and is
found by its id wherever it lies below ``sessions``. The place says when it began, so it is kept."""

import re
from collections.abc import Mapping
from pathlib import Path

from ..base import ToolFailed
from ..common.carried import set_aside, write_all
from ..reasons import reason

NUMBER = re.compile(r"[0-9a-f-]{36}")
NAME = re.compile(r"\d{4}/\d{2}/\d{2}/rollout-[0-9A-Za-z:.-]+-([0-9a-f-]{36})\.jsonl")


class CodexMoving:
    def find(self, home: Path, conversation: str) -> dict[str, Path]:
        if not NUMBER.fullmatch(conversation):
            return {}
        sessions = home / "sessions"
        found = [
            path for path in sessions.glob(f"*/*/*/rollout-*-{conversation}.jsonl") if not path.is_symlink()
        ]
        return {path.relative_to(sessions).as_posix(): path for path in found}

    def place(self, home: Path, conversation: str, files: Mapping[str, bytes], working_dir: Path) -> None:
        for name in files:
            match = NAME.fullmatch(name)
            if match is None or match.group(1) != conversation:
                raise ToolFailed(reason("conversation_not_opened"))
        write_all({home / "sessions" / name: content for name, content in files.items()})

    def put_away(self, home: Path, conversation: str) -> None:
        for path in self.find(home, conversation).values():
            set_aside(path)
