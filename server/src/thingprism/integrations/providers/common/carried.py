"""Writing the files of a conversation that came from another computer, for all vendors."""

import contextlib
import shutil
from collections.abc import Mapping
from pathlib import Path

from ..base import ToolFailed
from ..reasons import reason

AWAY = ".moved"


def write_all(files: Mapping[Path, bytes]) -> None:
    """All or none. Nothing that is there is replaced. Folders may be links: accounts share their history
    that way, and who can put a link there can write there anyway."""
    written: list[Path] = []
    try:
        for path, content in files.items():
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with path.open("xb") as out:
                written.append(path)
                out.write(content)
            path.chmod(0o600)
    except FileExistsError as exc:
        _undo(written)
        raise ToolFailed(reason("conversation_there")) from exc
    except OSError as exc:
        _undo(written)
        raise ToolFailed(reason("conversation_not_written")) from exc


def _undo(written: list[Path]) -> None:
    for path in written:
        with contextlib.suppress(OSError):
            path.unlink()


def set_aside(path: Path) -> None:
    """Under a name the tool does not look for. Not deleted: it is somebody's work."""
    goal = path.with_name(path.name + AWAY)
    number = 2
    while goal.exists():
        goal = path.with_name(f"{path.name}{AWAY}{number}")
        number += 1
    shutil.move(path, goal)
