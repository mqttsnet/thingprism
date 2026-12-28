"""A Claude Code conversation is ``projects/<folder>/<id>.jsonl``, and beside it a directory ``<id>`` with
what its helpers did. ``<folder>`` is the working folder with everything but letters and digits as ``-``:
Claude Code only finds a conversation from the folder it belongs to, so it is put under the new one."""

import os
import re
from collections.abc import Mapping
from pathlib import Path

from ..base import ToolFailed
from ..common.carried import set_aside, write_all
from ..reasons import reason

NUMBER = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
MAIN = "conversation.jsonl"
BESIDE = "beside/"
PART = re.compile(r"beside/(?:[A-Za-z0-9._-]+/){0,4}[A-Za-z0-9._-]+")
LONGEST = 200
"""Claude Code shortens longer names in a way of its own, which is not known here."""


def folder_name(working_dir: Path) -> str:
    """As Claude Code names it. It looks up where a link leads to first, as in ``/tmp`` on macOS."""
    name = re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(working_dir))
    if len(name) > LONGEST:
        raise ToolFailed(reason("working_dir_too_long"))
    return name


class ClaudeMoving:
    def find(self, home: Path, conversation: str) -> dict[str, Path]:
        if not NUMBER.fullmatch(conversation):
            return {}
        main = next(
            (p for p in (home / "projects").glob(f"*/{conversation}.jsonl") if not p.is_symlink()), None
        )
        if main is None:
            return {}
        found, beside = {MAIN: main}, main.with_suffix("")
        for folder, _folders, names in os.walk(beside):  # does not follow links
            for name in names:
                path = Path(folder, name)
                if not path.is_symlink():
                    found[BESIDE + path.relative_to(beside).as_posix()] = path
        return found

    def place(self, home: Path, conversation: str, files: Mapping[str, bytes], working_dir: Path) -> None:
        if MAIN not in files or not NUMBER.fullmatch(conversation):
            raise ToolFailed(reason("conversation_not_opened"))
        folder = home / "projects" / folder_name(working_dir)
        goals: dict[Path, bytes] = {folder / f"{conversation}.jsonl": files[MAIN]}
        for name, content in files.items():
            if name == MAIN:
                continue
            if not PART.fullmatch(name) or ".." in name.split("/"):
                raise ToolFailed(reason("conversation_not_opened"))
            goals[folder / conversation / name.removeprefix(BESIDE)] = content
        write_all(goals)

    def put_away(self, home: Path, conversation: str) -> None:
        main = self.find(home, conversation).get(MAIN)
        if main is None:
            return
        beside = main.with_suffix("")
        set_aside(main)
        if beside.is_dir():
            set_aside(beside)
