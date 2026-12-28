"""``thingprism attach <window>``: a window that runs in ThingPrism, in the user's own terminal.

As with tmux: the program does not notice, others who look at it stay, and leaving (Ctrl+]) ends nothing.
"""

import asyncio
import contextlib
import os
import shutil
import signal
import sys
from pathlib import Path

from ..instances.records import Record, Records
from . import known, wire
from .known import Connection, ScreenId
from .wire import Size

LEAVE = b"\x1d"
"""Ctrl+]. Not used by the official tools, and known from telnet for the same."""


def find(run_folder: Path, wanted: str) -> tuple[Record, ScreenId] | list[Record]:
    """By name, or by the beginning of the number. Several or none: the ones there are, to choose from."""
    there = [record for record in Records(run_folder).all() if record.screen]
    named = [r for r in there if r.spec.name == wanted] or [
        r for r in there if len(wanted) >= 4 and str(r.instance_id).startswith(wanted)
    ]
    if len(named) == 1 and (screen := known.find(run_folder, named[0].run_id)) is not None:
        return named[0], screen
    return named or there


def run(run_folder: Path, wanted: str) -> int:
    if sys.platform == "win32":
        print("attach 还不支持 Windows", file=sys.stderr)
        return 2
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("请在终端里运行 attach", file=sys.stderr)
        return 2
    found = find(run_folder, wanted)
    if isinstance(found, list):
        print(f"找不到窗口「{wanted}」" if found else "没有开在 ThingPrism 里的窗口", file=sys.stderr)
        for record in found:
            print(f"  {str(record.instance_id)[:8]}  {record.spec.name}", file=sys.stderr)
        return 1
    record, screen = found
    print(f"「{record.spec.name}」 按 Ctrl+] 离开，窗口会继续运行")
    try:
        asyncio.run(_attach(screen))
    except OSError:
        print("这个窗口的画面已经关了", file=sys.stderr)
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
