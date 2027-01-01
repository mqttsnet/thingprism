"""``thingprism open <window>`` and ``attach``: the windows of this computer in the user's own terminal.

``attach`` shows one that is open. ``open`` also has it opened, by the server it belongs to: with every check
of the button on the page, so that an account never goes without its proxy because somebody used a terminal.
The server learns which computer asks, and that is all it needs (``modules/instances/here.py``).
"""

import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from thingprism.integrations.providers.registry import registry

from . import background
from .connections import Connection, Connections, open_link
from .instances.records import Records
from .link import LinkError
from .protocol import WindowHere
from .screens import attach, known
from .words import plain, said, say

PATIENCE = 15.0
"""Seconds: somebody sits there and waits."""
AT_REST = ("stopped", "failed")
OPENS_SECONDS, LOOK_SECONDS, ASK_SECONDS = 90.0, 0.3, 2.0


@dataclass(frozen=True, slots=True)
class Found:
    connection: Connection
    window: WindowHere


def run_folders(root: Path) -> list[Path]:
    """Where the windows of this computer are written down: the app's own, and those of every server."""
    return [root / "run", *sorted((root / "s").glob("*/run"))]


def open_window(root: Path, wanted: str | None) -> int:
    """``wanted``: nothing to choose from a list."""
    if (problem := attach.problem_here()) is not None:
        return _fail(problem)
    connections = Connections(root)
    if not connections.all():
        return _fail(say("not_connected"))
    everything: list[Found] = []
    away = False
    for connection in connections.all():
        try:
            link = open_link(connection, patience=PATIENCE)
            try:
                everything += [Found(connection, window) for window in link.windows().windows]
            finally:
                link.close()
        except LinkError as exc:
            print(_why(exc, connection), file=sys.stderr)
            away = True
            everything += _open_here(connections, connection)
    if away and not everything:
        return 1  # nothing is known of its windows, and that it cannot be reached is said
    chosen = _choose(everything, wanted, away=away)
    return _open(connections, chosen) if chosen is not None else 1


def _open_here(connections: Connections, connection: Connection) -> list[Found]:
    """The windows that are open, as this computer knows itself: nobody else is needed to show one."""
    folder = connections.folder(connection.id) / "run"
    there = [record for record in Records(folder).all() if record.screen and _screen(folder, record.run_id)]
    return [
        Found(
            connection,
            WindowHere(
                id=record.instance_id,
                name=record.spec.name,
                tool=_tool(record.provider),
                state="running",
                screen=True,
                run_id=record.run_id,
            ),
        )
        for record in there
    ]


def _tool(provider: str) -> str:
    found = registry.get(provider)
    return found.descriptor.name if found is not None else provider


def matching(windows: list[Found], wanted: str) -> list[Found]:
    """By its name, or by a part of its number."""
    return [f for f in windows if f.window.name == wanted] or [
        f for f in windows if attach.means(wanted, f.window.id)
    ]


def _choose(windows: list[Found], wanted: str | None, *, away: bool = False) -> Found | None:
    """``away``: a server could not be reached, so of its windows only the open ones are known."""
    if not windows:
        _fail(say("windows_none"))
        return None
    found = matching(windows, wanted) if wanted is not None else windows
    if len(found) == 1 and wanted is not None:
        return found[0]
    if not found:
        _fail(say("window_untold" if away else "window_unknown", name=wanted))
        for each in windows:
            print(f"  {_line(each)}", file=sys.stderr)
        return None
    print(say("which", name=wanted) if wanted is not None else say("windows_here"))
    for number, each in enumerate(found, 1):
        print(f"  {number}  {_line(each)}")
    answer = input(say("which?")).strip()
    return found[int(answer) - 1] if answer.isdigit() and 1 <= int(answer) <= len(found) else None


def _line(each: Found) -> str:
    window = each.window
    parts = [str(window.id)[-8:], window.name, window.tool, each.connection.workspace]
    return plain("  ".join([*parts, say("is_open")] if window.state not in AT_REST else parts))


def _open(connections: Connections, found: Found) -> int:
    window, run_folder = found.window, connections.folder(found.connection.id) / "run"
    link = open_link(found.connection, patience=PATIENCE)
    try:
        if _screen(run_folder, window.run_id) is None:
            if not _is_worked_for(connections, found.connection):
                return _fail(say("not_running", command=_as_typed()))
            if window.state in AT_REST:
                print(say("opening", name=window.name))
                window = link.open_window(window.id)
        until, asked = time.monotonic() + OPENS_SECONDS, time.monotonic()
        while (screen := _screen(run_folder, window.run_id)) is None:
            if window.state in AT_REST:  # it was opened, and that went wrong
                return _fail(said(window.reason) if window.reason else say("screen_gone"))
            if window.state in ("running", "waiting") and not window.screen:
                return _fail(say("open_elsewhere", name=window.name))
            if time.monotonic() > until:
                return _fail(say("opens_slowly", name=window.name))
            time.sleep(LOOK_SECONDS)
            if time.monotonic() - asked > ASK_SECONDS:
                if not _is_worked_for(connections, found.connection):
                    return _fail(say("not_running", command=_as_typed()))
                asked = time.monotonic()
                window = next((w for w in link.windows().windows if w.id == window.id), window)
    except LinkError as exc:
        return _fail(_why(exc, found.connection))
    finally:
        link.close()
    return attach.show(window.name, screen)


def _is_worked_for(connections: Connections, connection: Connection) -> bool:
    """Whether somebody here would open a window. The server notices only after more than a minute that nobody
    does, so it is not asked. A runner that has just started counts: it gets there in a moment."""
    return connections.is_worked_for(connection.id) or background.is_running(connections.root)


def _as_typed() -> str:
    """This program by the name it was called, which is one that is found here."""
    return sys.argv[0] if getattr(sys, "frozen", False) else "thingprism"


def _screen(run_folder: Path, run_id: uuid.UUID | None) -> known.ScreenId | None:
    return known.find(run_folder, run_id) if run_id is not None else None


def _why(exc: LinkError, connection: Connection) -> str:
    if exc.why is not None and exc.why.code not in ("not_found", ""):
        return said(exc.why)
    return say("server_old" if exc.answered else "server_away", server=connection.server)


def _fail(words: str) -> int:
    print(words, file=sys.stderr)
    return 1
