"""A Codex conversation is one file, ``sessions/<year>/<month>/<day>/rollout-<when>-<id>.jsonl``, and is
found by its id wherever it lies below ``sessions``. The place says when it began, so it is kept.

Codex may have compressed it (``….jsonl.zst``). It is taken along as it was before, which every version of
Codex reads."""

import re
from collections.abc import Mapping
from pathlib import Path

from ..base import ToolFailed
from ..common import packed
from ..common.carried import set_aside, write_all
from ..reasons import reason

NUMBER = re.compile(r"[0-9a-f-]{36}")
NAME = re.compile(r"\d{4}/\d{2}/\d{2}/rollout-[0-9A-Za-z:.-]+-([0-9a-f-]{36})\.jsonl")


class CodexMoving:
    def find(self, home: Path, conversation: str) -> dict[str, Path]:
        sessions = home / "sessions"
        # Of two with the same plain name that one counts, for Codex as well, so it comes last.
        found = sorted(_all(sessions, conversation), key=packed.is_packed, reverse=True)
        return {packed.plain(path).relative_to(sessions).as_posix(): path for path in found}

    def place(self, home: Path, conversation: str, files: Mapping[str, bytes], working_dir: Path) -> None:
        for name in files:
            match = NAME.fullmatch(name)
            if match is None or match.group(1) != conversation:
                raise ToolFailed(reason("conversation_not_opened"))
        write_all({home / "sessions" / name: content for name, content in files.items()})

    def put_away(self, home: Path, conversation: str) -> None:
        for path in _all(home / "sessions", conversation):
            set_aside(path)


def _all(sessions: Path, conversation: str) -> list[Path]:
    if not NUMBER.fullmatch(conversation):
        return []
    found = (
        path
        for end in ("", packed.SUFFIX)
        for path in sessions.glob(f"*/*/*/rollout-*-{conversation}.jsonl{end}")
    )
    return [path for path in found if not path.is_symlink()]
