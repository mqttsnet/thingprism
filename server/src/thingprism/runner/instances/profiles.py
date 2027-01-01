"""Where accounts and windows keep their things.

::

    ~/.thingprism/
        a/<8 letters>/   one account's directory; signed in once, used for good
        k/<8 letters>/   one tool's directory for windows with an API key or the gateway; no sign-in
        d/<8 letters>/   the window data of one desktop window and account
        t/<8 letters>/   the folder of one temporary window, see ``temporary``
        run/             scripts, locks and records of running windows

Names are short because some tools put a socket below their directory and systems limit how long
such a path may be (104 characters on macOS). Every directory carries a note saying whose it is.
Only a directory with the right note is ever deleted, and links inside are removed, not followed:
behind them are the user's own files.
"""

import contextlib
import fnmatch
import hashlib
import os
import shutil
import stat
import uuid
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any, Literal

from thingprism.integrations.providers.base import Identity
from thingprism.integrations.providers.common.files import read_json, write_json
from thingprism.integrations.providers.common.links import OWN, is_link, remove_link

Kind = Literal["account", "key", "window", "temporary"]
FOLDERS: dict[Kind, str] = {"account": "a", "key": "k", "window": "d", "temporary": "t"}
OWNER = "owner.json"
SIGNED_IN = "signed-in.json"
SET_ASIDE = "moving"
"""Where a sign-in waits that is being moved to another computer."""
MADE_BY = "thingprism"


class NotOurs(Exception):
    """A directory without our note, or with someone else's. It is left alone."""


class Profiles:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.run = root / "run"

    def _private(self, path: Path) -> Path:
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        if os.name == "posix" and stat.S_IMODE(path.stat().st_mode) != 0o700:
            path.chmod(0o700)
        return path

    def prepare(self) -> None:
        self._private(self.root)
        self._private(self.run)

    # ------------------------------------------------------------ directories

    def find(self, kind: Kind, key: str) -> Path | None:
        for path in self._names(kind, key):
            owner = self._owner(path)
            if owner is not None and owner.get("key") == key:
                return path
            if not path.exists():
                return None
        return None

    def get(self, kind: Kind, key: str, provider: str) -> Path:
        """The directory of an account or window, made when it is not there yet."""
        for path in self._names(kind, key):
            owner = self._owner(path)
            if owner is not None and owner.get("key") == key:
                return self._private(path)
            if path.exists():
                continue  # another one's, or not ours: the next longer name
            self.prepare()
            self._private(path.parent)
            self._private(path)
            self._private(path / OWN)
            write_json(
                path / OWN / OWNER, {"made_by": MADE_BY, "kind": kind, "key": key, "provider": provider}
            )
            return path
        raise RuntimeError("no free name")  # pragma: no cover - 2^224 collisions

    def _names(self, kind: Kind, key: str) -> Iterator[Path]:
        """Not the start of the id: ids made in the same minute begin alike."""
        digest = hashlib.sha256(key.encode()).hexdigest()
        for length in range(8, len(digest), 4):
            yield self.root / FOLDERS[kind] / digest[:length]

    @staticmethod
    def _owner(path: Path) -> dict[str, Any] | None:
        value = read_json(path / OWN / OWNER)
        return value if isinstance(value, dict) and value.get("made_by") == MADE_BY else None

    def all(self, kind: Kind) -> dict[str, Path]:
        """Key -> directory of everything that is ours."""
        found: dict[str, Path] = {}
        with contextlib.suppress(OSError):
            for path in sorted((self.root / FOLDERS[kind]).iterdir()):
                owner = self._owner(path)
                if owner is not None and isinstance(owner.get("key"), str):
                    found[owner["key"]] = path
        return found

    def of_provider(self, kind: Kind, provider: str) -> list[Path]:
        owners = {path: self._owner(path) for path in self.all(kind).values()}
        return [
            path for path, owner in owners.items() if owner is not None and owner.get("provider") == provider
        ]

    def remove(self, kind: Kind, key: str) -> bool:
        """Delete a directory and nothing beyond it. False: there was none."""
        path = self.find(kind, key)
        if path is None:
            return False
        if is_link(path) or not path.resolve().is_relative_to(self.root.resolve()):
            raise NotOurs(str(path))
        _delete(path)
        return True

    # ------------------------------------------------------------ who signed in

    @staticmethod
    def remember_identity(home: Path, identity: Identity) -> None:
        """Noted beside the sign-in, on this computer only, to notice when somebody else is signed in."""
        folder = home / OWN
        folder.mkdir(exist_ok=True, mode=0o700)
        write_json(folder / SIGNED_IN, {"key": identity.key, "email": identity.email})

    @staticmethod
    def forget_identity(home: Path) -> None:
        """The sign-in has left: whoever signs in here next is the first one again."""
        (home / OWN / SIGNED_IN).unlink(missing_ok=True)

    @staticmethod
    def known_identity(home: Path) -> Identity | None:
        value = read_json(home / OWN / SIGNED_IN)
        return Identity(key=value.get("key"), email=value.get("email")) if isinstance(value, dict) else None

    # ------------------------------------------------------------ copying a window's data

    @staticmethod
    def copy_space(source: Path, target: Path, names: Iterable[str], never: Iterable[str]) -> list[str]:
        """Take along the named settings from another window's data. Everything not named stays, and
        what may hold a sign-in is refused even when named. Returns what was copied."""
        refused = tuple(never)
        copied: list[str] = []
        for name in names:
            origin, goal = source / name, target / name
            if goal.exists() or is_link(origin) or not origin.exists() or _matches(name, refused):
                continue
            goal.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if origin.is_dir():
                shutil.copytree(
                    origin,
                    goal,
                    symlinks=True,
                    ignore=lambda _folder, items: [i for i in items if _matches(i, refused)],
                )
            else:
                shutil.copyfile(origin, goal)
            copied.append(name)
        return copied


def _matches(name: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatch(part, p) for part in Path(name).parts for p in patterns)


def _delete(path: Path) -> None:
    """Remove a tree from the inside out. Links are taken away as links."""
    if is_link(path):
        remove_link(path)
        return
    if not path.is_dir():
        if os.name == "nt":
            path.chmod(stat.S_IWRITE)
        path.unlink()
        return
    for child in path.iterdir():
        _delete(child)
    path.rmdir()


def being_moved(home: Path) -> bool:
    """The account's sign-in is on its way to another computer (``runner.moving``)."""
    return (home / OWN / SET_ASIDE).is_dir()


def window_key(instance_id: uuid.UUID | str, account_id: uuid.UUID | str | None) -> str:
    """One set of window data per window and account, so switching back finds the earlier one."""
    return f"{instance_id}/{account_id or ''}"
