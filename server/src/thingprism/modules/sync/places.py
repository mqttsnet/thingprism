"""Never two computers under one number.

The number a computer writes under, its clock, its token and the key are in the database. A backup that is
restored somewhere else, or a data folder that is copied, would make two computers of one: they would write
under the same number and undo each other's changes unseen.

So there is a small file beside the database that is in no backup. It says which installation this is and
what was written into the last box. Before anything is written, it is compared with what the database says:

- the file is missing, or another one: this is a copy, or a backup from somewhere else;
- it knows of a later box than the database: a backup was put back here.

And whatever happened to both together, such as a copied disk, shows in the box: beside our name stands
something we did not write. In each case the computer takes another number before it writes again
(``exchanging``).
"""

import json
import os
import secrets
import uuid
from pathlib import Path
from typing import Literal

from .kept import Kept, Place

Where = Literal["here", "restored", "elsewhere"]


def _path(folder: Path, workspace_id: uuid.UUID) -> Path:
    return folder / f"sync-{workspace_id.hex}.json"


def settle_here(folder: Path, workspace_id: uuid.UUID) -> Place:
    """A new file, for a number that was just taken."""
    path = _path(folder, workspace_id)
    path.unlink(missing_ok=True)
    name = secrets.token_hex(16)
    _write(path, name, "")
    return Place(name=name, file=_same_file(path))


def where(folder: Path, workspace_id: uuid.UUID, kept: Kept) -> Where:
    path = _path(folder, workspace_id)
    try:
        found = json.loads(path.read_text())
        name, mark, file = str(found["name"]), str(found["mark"]), _same_file(path)
    except (OSError, ValueError, KeyError, TypeError):
        return "elsewhere"
    if name != kept.place.name or file != kept.place.file:
        return "elsewhere"
    return "here" if mark in ("", *kept.marks) else "restored"


def remember(folder: Path, workspace_id: uuid.UUID, kept: Kept) -> None:
    """Before the box leaves, and after the database knows of it. If this is lost, the file knows of the box
    before, which the database knows as well."""
    _write(_path(folder, workspace_id), kept.place.name, kept.marks[-1])


def leave(folder: Path, workspace_id: uuid.UUID) -> None:
    _path(folder, workspace_id).unlink(missing_ok=True)


def _write(path: Path, name: str, mark: str) -> None:
    # Into the same file: one that takes its place would be another one, as a copy is.
    with open(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600), "w") as file:
        file.write(json.dumps({"name": name, "mark": mark}))
        file.truncate()
        file.flush()
        os.fsync(file.fileno())


def _same_file(path: Path) -> str:
    """What a copy does not have: its number on the disk, and when it was made where the system says so."""
    found = path.stat()
    return f"{found.st_ino}:{getattr(found, 'st_birthtime_ns', 0)}"
