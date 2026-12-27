"""A fake ``opencode`` (version 2): a window, with the shared server or one of its own.

What it knows is in one database. The shared server keeps the folder it was started with, whatever the
window says; only ``--standalone`` uses the folder of the window.
"""

import os
import sys
from pathlib import Path

from common import SECRET, load, record, settings, stay


def data(alone: bool) -> Path:
    usual = Path(os.environ["HOME"]) / ".local" / "share"
    chosen = os.environ.get("XDG_DATA_HOME")
    return (Path(chosen) if alone and chosen else usual) / "opencode"


def main() -> None:
    args = sys.argv[1:]
    if args[:1] == ["--version"]:
        print(settings().get("version", "2.0.3"))
        return
    alone = "--standalone" in args
    folder = data(alone)
    folder.mkdir(parents=True, exist_ok=True)
    database = folder / "opencode.db"
    before = database.read_text() if database.exists() else ""
    record("opencode", mode="interactive", database=str(database), signed_in=before != "")
    load()
    if settings().get("connect"):  # the user goes through /connect
        database.write_text(SECRET)
    stay(lambda: None)


if __name__ == "__main__":
    main()
