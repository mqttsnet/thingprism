"""``thingprism attach <window>``: a window that runs in ThingPrism, in the user's own terminal.

As with tmux: the program does not notice, others who look at it stay, and leaving (Ctrl+]) ends nothing.
"""

import asyncio
import contextlib
import os
import shutil
import signal
import sys
import uuid
from collections.abc import Sequence
from pathlib import Path

from ..instances.records import Record, Records
from ..words import plain, say
from . import known, wire
from .known import Connection, ScreenId
from .wire import Size

LEAVE = b"\x1d"
"""Ctrl+]. Not used by the official tools, and known from telnet for the same."""


SHORTEST = 4
"""Of a part of a window's number."""


def means(wanted: str, number: uuid.UUID) -> bool:
    """The beginning of a number is the time it was made, so windows made together differ only at the end."""
    text = str(number)
    return len(wanted) >= SHORTEST and (text.startswith(wanted) or text.endswith(wanted))


def find(run_folders: Sequence[Path], wanted: str | None) -> tuple[Record, ScreenId] | list[Record]:
    """By name, or by a part of the number; ``None``: the only one there is. Several or none: the ones there
    are, to choose from.
    ``run_folders``: the app's own windows, and those of every server this computer works for."""
    there = [(folder, r) for folder in run_folders for r in Records(folder).all() if r.screen]
    named = [(f, r) for f, r in there if wanted is None or r.spec.name == wanted]
    named = named or [(f, r) for f, r in there if wanted is not None and means(wanted, r.instance_id)]
    if len(named) == 1:
        folder, record = named[0]
        if (screen := known.find(folder, record.run_id)) is not None:
            return record, screen
    return [record for _, record in named or there]


def problem_here() -> str | None:
    """Why a window cannot be shown where this was typed."""
    if sys.platform == "win32":
        return say("not_on_windows")
    return None if sys.stdin.isatty() and sys.stdout.isatty() else say("only_in_terminal")


def run(run_folders: Sequence[Path], wanted: str | None) -> int:
    if (problem := problem_here()) is not None:
        print(problem, file=sys.stderr)
        return 2
    found = find(run_folders, wanted)
    if isinstance(found, list):
        words = say("screens_none") if not found else say("say_which", command="attach")
        if found and wanted is not None:
            words = say("window_unknown", name=wanted)
        print(words, file=sys.stderr)
        for record in found:
            print(plain(f"  {str(record.instance_id)[-8:]}  {record.spec.name}"), file=sys.stderr)
        return 1
    record, screen = found
    return show(record.spec.name, screen)


def show(name: str, screen: ScreenId) -> int:
    """Until the user leaves or the window ends."""
    print(say("attached", name=name))
    try:
        asyncio.run(_attach(screen))
    except OSError:
        print(say("screen_gone"), file=sys.stderr)
        return 1
    return 0


async def _attach(screen: ScreenId) -> None:
    import termios
    import tty

    keyboard, before = sys.stdin.fileno(), termios.tcgetattr(sys.stdin.fileno())
    loop = asyncio.get_running_loop()
    async with known.connect(screen) as connection:
        typed: asyncio.Queue[bytes] = asyncio.Queue()
        try:
            tty.setraw(keyboard)
            loop.add_reader(keyboard, lambda: typed.put_nowait(os.read(keyboard, 65536)))
            loop.add_signal_handler(signal.SIGWINCH, lambda: loop.create_task(_fit(connection)))
            await _fit(connection)
            ways = [asyncio.create_task(_show(connection)), asyncio.create_task(_type(connection, typed))]
            await asyncio.wait(ways, return_when=asyncio.FIRST_COMPLETED)
            for way in ways:
                way.cancel()
            await asyncio.gather(*ways, return_exceptions=True)
        finally:
            loop.remove_reader(keyboard)
            loop.remove_signal_handler(signal.SIGWINCH)
            termios.tcsetattr(keyboard, termios.TCSADRAIN, before)
            # A full-screen program stays behind in its own mode; the user's terminal goes back to theirs.
            _write(b"\x1b[?1049l\x1b[?25h\x1b[?2004l\x1b[?1l\x1b[0m\r\n")


async def _fit(connection: Connection) -> None:
    size = shutil.get_terminal_size()
    with contextlib.suppress(OSError, ValueError):
        await connection.resize(Size(cols=size.columns, rows=size.lines))


async def _show(connection: Connection) -> None:
    async for kind, content in connection.frames():
        if kind == wire.OUTPUT:
            _write(content)
        elif kind == wire.CLEAR:
            _write(b"\x1b[0m\x1b[2J\x1b[H")
        elif kind == wire.ENDED:
            return


async def _type(connection: Connection, typed: "asyncio.Queue[bytes]") -> None:
    while data := await typed.get():
        before, leave, _after = data.partition(LEAVE)
        if before:
            await connection.type(before)
        if leave:
            return


def _write(data: bytes) -> None:
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()
