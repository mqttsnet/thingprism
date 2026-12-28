"""The process that holds one window's terminal. Started with a configuration file only the user can read::

    {"command": [...], "folder": "…", "token": "…", "cols": 120, "rows": 36}

It deletes the file, opens the terminal, prints ``{"port": n}`` and serves viewers until the program in it
is over and everybody has seen that. It listens on this computer only, and answers nobody without the
token.
"""

import argparse
import asyncio
import contextlib
import hmac
import json
import signal
import sys
import threading
from collections import deque
from pathlib import Path

from pydantic import BaseModel, ValidationError

from . import wire
from .keys import KEYS, Modes
from .questions import Questions
from .terminal import PseudoTerminal, open_terminal
from .wire import Greeting, Size

KEPT = 512 * 1024
"""Enough to show a window again as it was, and little enough for many windows."""
BEHIND_MOST = 4 * 1024 * 1024
"""A viewer who takes nothing off is let go, and may come again. The program must not wait for them."""
LINGER_SECONDS = 20.0
"""How long the last picture stays after the end: whoever looks should see how it went."""


class Config(BaseModel):
    command: list[str]
    folder: str
    token: str
    cols: int = 120
    rows: int = 36


class Screen:
    def __init__(self, terminal: PseudoTerminal, token: str, size: Size) -> None:
        self._terminal = terminal
        self._token = token
        self._size = size
        self._modes = Modes()
        self._questions = Questions()
        self._kept: deque[bytes] = deque()
        self._length = 0
        self._viewers: set[asyncio.StreamWriter] = set()
        self._typed: asyncio.Queue[bytes] = asyncio.Queue(maxsize=1000)
        self.over = asyncio.Event()

    # ------------------------------------------------------------ the program's side

    def pump(self, loop: asyncio.AbstractEventLoop) -> None:
        """On a thread of its own: reading from a terminal blocks."""
        while data := self._terminal.read():
            loop.call_soon_threadsafe(self._wrote, data)
        loop.call_soon_threadsafe(self._ended)

    def _wrote(self, written: bytes) -> None:
        data, answers = self._questions.take(written)
        if answers:
            with contextlib.suppress(asyncio.QueueFull):  # it does not read, so it does not wait for them
                self._typed.put_nowait(answers)
        self._show(data)

    def _show(self, data: bytes) -> None:
        if not data:
            return
        self._modes.saw(data)
        self._kept.append(data)
        self._length += len(data)
        while self._length > KEPT and len(self._kept) > 1:
            self._length -= len(self._kept.popleft())
        self._send(wire.OUTPUT, data)

    def _ended(self) -> None:
        self._show(self._questions.rest())
        self._send(wire.ENDED)
        self.over.set()

    async def type(self) -> None:
        """What was typed goes in one after the other, on a thread: a program that does not read must not
        stop everybody from seeing."""
        while True:
            data = await self._typed.get()
            with contextlib.suppress(OSError):
                await asyncio.to_thread(self._terminal.write, data)

    # ------------------------------------------------------------ the viewers' side

    def _send(self, kind: bytes, content: bytes = b"") -> None:
        for viewer in list(self._viewers):
            if viewer.transport.get_write_buffer_size() > BEHIND_MOST:
                self._viewers.discard(viewer)
                viewer.transport.abort()
                continue
            for start in range(0, max(1, len(content)), wire.LONGEST):
                viewer.write(wire.pack(kind, content[start : start + wire.LONGEST]))

    async def meet(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            async with asyncio.timeout(10):
                line = await reader.readline()
            greeting = Greeting.model_validate_json(line)
            if not hmac.compare_digest(greeting.token.encode(), self._token.encode()):
                return
            if greeting.watch:
                self._show_all(writer)
            await self._listen(reader)
        except (ValidationError, TimeoutError, ConnectionError, ValueError):
            pass
        finally:
            self._viewers.discard(writer)
            writer.close()

    def _show_all(self, writer: asyncio.StreamWriter) -> None:
        # No ``await`` in here: nothing the program writes can slip in between the two.
        writer.write(wire.pack(wire.SIZE, self._size.model_dump_json().encode()))
        writer.write(wire.pack(wire.CLEAR))
        everything = b"".join(self._kept)
        for start in range(0, len(everything), wire.LONGEST):
            writer.write(wire.pack(wire.OUTPUT, everything[start : start + wire.LONGEST]))
        if self.over.is_set():
            writer.write(wire.pack(wire.ENDED))
        self._viewers.add(writer)

    async def _listen(self, reader: asyncio.StreamReader) -> None:
        while (frame := await wire.read(reader)) is not None:
            kind, content = frame
            typed = self._as_typed(kind, content)
            if typed and not self.over.is_set():
                await self._typed.put(typed)
            elif kind == wire.SIZE:
                self._size = Size.model_validate_json(content)
                self._terminal.resize(self._size)
                self._send(wire.SIZE, self._size.model_dump_json().encode())

    def _as_typed(self, kind: bytes, content: bytes) -> bytes:
        if kind == wire.INPUT:
            return content
        text = content.decode("utf-8", "replace")
        if kind == wire.PASTE:
            return self._modes.pasted(text)
        return next((self._modes.key(name) for name in KEYS if kind == wire.KEY and name == text), b"")


async def serve(config: Config) -> None:
    size = Size(cols=config.cols, rows=config.rows)
    terminal = open_terminal(config.command, Path(config.folder), size)
    screen = Screen(terminal, config.token, size)
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    if sys.platform != "win32":
        for number in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(number, stop.set)
        loop.add_signal_handler(signal.SIGHUP, lambda: None)  # the terminal ThingPrism was started from
    server = await asyncio.start_server(screen.meet, "127.0.0.1", 0)
    print(json.dumps({"port": server.sockets[0].getsockname()[1]}), flush=True)
    threading.Thread(target=screen.pump, args=(loop,), daemon=True).start()
    typing = asyncio.create_task(screen.type())
    ending = [asyncio.create_task(stop.wait()), asyncio.create_task(screen.over.wait())]
    await asyncio.wait(ending, return_when=asyncio.FIRST_COMPLETED)
    if not stop.is_set():
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(LINGER_SECONDS):
                await stop.wait()
    typing.cancel()
    server.close()
    terminal.close()


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True, type=Path)
    path: Path = parser.parse_args(arguments).config
    try:
        config = Config.model_validate_json(path.read_bytes())
    finally:
        path.unlink(missing_ok=True)
    asyncio.run(serve(config))


if __name__ == "__main__":
    main()
