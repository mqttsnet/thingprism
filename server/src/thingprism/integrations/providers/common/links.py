"""Letting every account see the user's own history, skills and settings.

An account's directory holds its sign-in for itself; the rest are links to the tool's original
directory. Links go wrong in known ways, so they are looked at again before every start:

- A program that saves by replacing the file turns the link into a file of its own. When the
  original did not change meanwhile, the program's version is what the user saved: it is written
  to the original and the link comes back. When both changed, the original wins and the other
  version is set aside, never thrown away.
- Windows links files only for administrators or in developer mode. There a copy is kept and
  reconciled with the same rule. Folders use junctions, which need no rights.
- A folder with content of its own, from before it was shared, is moved out of the way first; for
  the history its files are added to the original, since conversations have unique names.

Callers make sure no program is using the directory while this runs.
"""

import contextlib
import hashlib
import os
import shutil
import sys
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from ..base import Homes, Shared
from .files import read_json, write_atomic, write_json

OWN = ".tp"
"""ThingPrism's own folder inside an account's directory."""
STATE = "links.json"
ASIDE = "aside"


@dataclass(frozen=True, slots=True)
class Note:
    """Something worth a line in the log."""

    name: str
    what: Literal["saved_back", "set_aside", "merged", "copied", "not_shared"]


def is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def remove_link(path: Path) -> None:
    """Remove the link itself; what it points to is not touched."""
    if path.is_junction():
        os.rmdir(path)
    else:
        path.unlink()


def make_link(target: Path, link: Path, *, folder: bool) -> None:
    """Raises ``OSError`` where the system does not allow it."""
    try:
        os.symlink(target, link, target_is_directory=folder)
    except OSError:
        if sys.platform != "win32" or not folder:
            raise
        import _winapi

        _winapi.CreateJunction(str(target), str(link))


def _digest(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


class Links:
    """The shared part of one account's directory."""

    def __init__(self, homes: Homes) -> None:
        if homes.account is None:
            raise ValueError("the original directory is not linked to itself")
        self.home = homes.account
        self.original = homes.original
        self.share = homes.share
        self._state_file = self.home / OWN / STATE
        state = read_json(self._state_file)
        self._bases: dict[str, Any] = state if isinstance(state, dict) else {}
        self.notes: list[Note] = []

    def apply(self, items: Iterable[Shared]) -> list[Note]:
        """Make the directory match what the account shares. Returns what was out of the ordinary."""
        before = dict(self._bases)
        for item in items:
            if item.group not in self.share:
                self._unshare(item)
            elif item.kind == "dir":
                self._folder(item)
            else:
                self._file(item)
        if self._bases != before:
            self._state_file.parent.mkdir(exist_ok=True, mode=0o700)
            write_json(self._state_file, self._bases)
        return self.notes

    # ------------------------------------------------------------ folders

    def _folder(self, item: Shared) -> None:
        target, link = self.original / item.name, self.home / item.name
        target.mkdir(parents=True, exist_ok=True, mode=0o700)
        if is_link(link):
            if self._leads_to(link, target):
                return
            remove_link(link)
        elif link.is_dir():
            if any(link.iterdir()):
                if item.group == "history":
                    self._merge(link, target)
                    self.notes.append(Note(item.name, "merged"))
                self._set_aside(link, item)
            else:
                link.rmdir()
        elif link.exists():
            self._set_aside(link, item)
        make_link(target, link, folder=True)

    @staticmethod
    def _leads_to(link: Path, target: Path) -> bool:
        try:
            return os.path.samefile(link, target)
        except OSError:
            # A link to something that is not there yet: compare the text.
            return os.path.normpath(os.path.join(link.parent, os.readlink(link))) == str(target)

    @staticmethod
    def _merge(own: Path, target: Path) -> None:
        for path in sorted(own.rglob("*")):
            goal = target / path.relative_to(own)
            if path.is_symlink() or not path.is_file() or goal.exists():
                continue
            goal.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            shutil.move(path, goal)

    # ------------------------------------------------------------ files

    def _file(self, item: Shared) -> None:
        target, link = self.original / item.name, self.home / item.name
        if is_link(link):
            if self._leads_to(link, target):
                self._bases[item.name] = _digest(target)
                return
            remove_link(link)
        elif link.exists():
            self._reconcile(item, target, link)
        try:
            make_link(target, link, folder=False)
        except OSError:
            self._copy(item, target, link)
        self._bases[item.name] = _digest(target)

    def _reconcile(self, item: Shared, target: Path, own: Path) -> None:
        """``own`` is a file where the link was (or, without links, the copy). Afterwards the original
        holds what should be kept and ``own`` is gone."""
        mine, theirs, base = _digest(own), _digest(target), self._bases.get(item.name)
        if mine != theirs:
            if theirs is None or (base is not None and theirs == base):
                if theirs is not None:
                    self._keep_version(target, item)
                self.original.mkdir(parents=True, exist_ok=True, mode=0o700)
                write_atomic(target, own.read_bytes())
                self.notes.append(Note(item.name, "saved_back"))
            elif mine != base:
                self._set_aside(own, item)
                return
        own.unlink()

    def _copy(self, item: Shared, target: Path, link: Path) -> None:
        if not item.copy_fallback:
            self.notes.append(Note(item.name, "not_shared"))
            return
        with contextlib.suppress(FileNotFoundError):
            write_atomic(link, target.read_bytes(), mode=0o600)
            self.notes.append(Note(item.name, "copied"))

    # ------------------------------------------------------------ not shared any more

    def _unshare(self, item: Shared) -> None:
        link = self.home / item.name
        if not is_link(link):
            return
        remove_link(link)
        self._bases.pop(item.name, None)
        kept = self.home / OWN / ASIDE / item.name
        if kept.exists() and not is_link(kept):
            shutil.move(kept, link)

    # ------------------------------------------------------------ keeping things

    def _set_aside(self, path: Path, item: Shared) -> None:
        """Out of the way, under its own name when that is free, so that "do not share" brings it back."""
        folder = self.home / OWN / ASIDE
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        goal = folder / item.name
        if goal.exists():
            goal = folder / f"{item.name}.{time.strftime('%Y%m%d-%H%M%S')}.{os.urandom(2).hex()}"
        shutil.move(path, goal)
        self.notes.append(Note(item.name, "set_aside"))

    def _keep_version(self, target: Path, item: Shared) -> None:
        """The original as it was before the program's version replaces it."""
        folder = self.home / OWN / "before"
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        stamp = f"{time.strftime('%Y%m%d-%H%M%S')}.{os.urandom(2).hex()}"
        write_atomic(folder / f"{item.name}.{stamp}", target.read_bytes(), mode=0o600)
        kept = sorted(folder.glob(f"{item.name}.*"))
        for old in kept[:-5]:
            old.unlink(missing_ok=True)
