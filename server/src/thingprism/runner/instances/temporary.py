"""Folders of temporary windows: to try something without choosing where.

The tool works in ``t/<8 letters>/work``. Our own note lies beside it, not inside, so the tool never sees
it and a folder that is kept is the user's alone.

What somebody made in there may matter to them. So a folder goes only when the server asks for it
(seven days after the window was last open, or with the window), never while a window may still be
open in it, and keeping it moves it as a whole.
"""

import os
import shutil
import uuid
from collections.abc import Callable
from pathlib import Path

from thingprism.integrations.providers.base import ToolFailed

from ..reasons import reason
from .profiles import Profiles

WORK = "work"


def expanded(typed: str, home: Path) -> Path:
    """``~/code`` as people type it. Only the own home: ``~somebody`` stays what it is, and is not found."""
    return home / typed[2:] if typed.startswith(("~/", "~\\")) else Path(typed)


class TemporaryFolders:
    def __init__(self, profiles: Profiles, in_use: Callable[[Path], bool]) -> None:
        self.profiles = profiles
        self._in_use = in_use
        """Whether a window is open in this folder, or may be: not being sure counts as open."""

    def get(self, instance_id: uuid.UUID, provider: str) -> Path:
        """The window's folder, made when it is not there yet. Opening it again finds the same one."""
        work = self.profiles.get("temporary", str(instance_id), provider) / WORK
        work.mkdir(mode=0o700, exist_ok=True)
        return work

    def find(self, instance_id: uuid.UUID) -> Path | None:
        home = self.profiles.find("temporary", str(instance_id))
        work = home / WORK if home is not None else None
        return work if work is not None and work.is_dir() else None

    def keep(self, instance_id: uuid.UUID, target: str, home: Path) -> Path:
        """Move it to where the user wants it. ``target`` must not exist: nothing is merged or replaced."""
        work = self.find(instance_id)
        if work is None:
            raise ToolFailed(reason("temporary_gone"))
        goal = expanded(target, home)
        ours = self.profiles.root.resolve()
        if not goal.is_absolute() or ".." in goal.parts or goal.parent.resolve().is_relative_to(ours):
            raise ToolFailed(reason("keep_bad_path"))
        if os.path.lexists(goal):
            raise ToolFailed(reason("keep_exists"))
        if not goal.parent.is_dir():
            raise ToolFailed(reason("keep_no_parent"))
        self._move(work, goal)
        self.profiles.remove("temporary", str(instance_id))
        return goal

    def _move(self, work: Path, goal: Path) -> None:
        try:
            os.rename(work, goal)
        except OSError:
            pass
        else:
            return  # on macOS and Linux an open window comes along: it stays in its folder
        # Another disk, or Windows, which does not move a folder somebody works in. A copy made while a
        # window goes on writing would miss its last files.
        if self._in_use(work):
            raise ToolFailed(reason("keep_close_first"))
        # Under a name of our own first: what is cleaned up after a failure is then surely ours.
        part = goal.with_name(f".{goal.name}.{uuid.uuid4().hex[:8]}.part")
        try:
            shutil.copytree(work, part, symlinks=True)
            if os.path.lexists(goal):
                raise FileExistsError(goal)
            os.rename(part, goal)
        except (OSError, shutil.Error) as exc:
            shutil.rmtree(part, ignore_errors=True)
            raise ToolFailed(reason("keep_failed")) from exc

    def remove(self, instance_id: uuid.UUID) -> bool:
        """False: there was none. Links in it are taken away as links."""
        work = self.find(instance_id)
        if work is not None and self._in_use(work):
            raise ToolFailed(reason("temporary_open"))
        return self.profiles.remove("temporary", str(instance_id))
