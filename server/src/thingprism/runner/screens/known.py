"""Starting a window's screen, finding it again after a restart, and connecting to it."""

import asyncio
import contextlib
import json
import re
import secrets
import subprocess
import sys
import threading
import uuid
from collections.abc import AsyncIterator, Sequence
from pathlib import Path

from pydantic import BaseModel, ValidationError

from thingprism.core.child_env import child_env
from thingprism.integrations.providers.base import ToolFailed
from thingprism.integrations.providers.common.files import write_atomic

from ..instances import process as processes
from ..instances.process import Known, ProcessId
from ..reasons import reason
from . import wire
from .keys import Key
from .wire import Greeting, Size

READY_SECONDS = 15.0
COMMANDS = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])")
"""Colours, movements and titles, which are no words."""


class ScreenId(BaseModel):
    """A running screen. On disk in a file only the user can read, since ``token`` opens it."""

    process: ProcessId
    port: int
    token: str


def _file(run_folder: Path, run_id: uuid.UUID | str) -> Path:
    return run_folder / f"{run_id}.screen.json"


def _command(config: Path) -> list[str]:
    if getattr(sys, "frozen", False):  # the desktop app's server is one program with subcommands
        return [sys.executable, "screen", "--config", str(config)]
    return [sys.executable, "-m", "thingprism.runner.screens.process", "--config", str(config)]


def start(command: Sequence[str], folder: Path, run_folder: Path, run_id: uuid.UUID | str) -> ScreenId:
    """Run ``command`` in a terminal of our own, and wait until that can be looked at."""
    token = secrets.token_urlsafe(24)
    config = run_folder / f"screen-{secrets.token_hex(6)}.json"
    content = {"command": list(command), "folder": str(folder), "token": token}
    write_atomic(config, json.dumps(content).encode(), mode=0o600)
    flags = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS if sys.platform == "win32" else 0
    env = child_env() | {"TERM": "xterm-256color", "COLORTERM": "truecolor", "TERM_PROGRAM": "ThingPrism"}
    try:
        started = subprocess.Popen(  # noqa: S603 - this program itself
            _command(config),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=sys.platform != "win32",
            creationflags=flags,
        )
        port = _port(started)
        identity = processes.identify(started.pid)
    finally:
        config.unlink(missing_ok=True)
    if port is None or identity is None:
        with contextlib.suppress(OSError):
            started.kill()
        raise ToolFailed(reason("terminal_not_opened"))
    # Collects the exit status later, so an ended one does not stay in the process list.
    threading.Thread(target=started.wait, name=f"screen-{port}", daemon=True).start()
    screen = ScreenId(process=identity, port=port, token=token)
    write_atomic(_file(run_folder, run_id), screen.model_dump_json().encode(), mode=0o600)
    return screen


def _port(process: "subprocess.Popen[bytes]") -> int | None:
    answer: list[bytes] = []

    def read() -> None:
        assert process.stdout is not None  # noqa: S101
        answer.append(process.stdout.readline())

    thread = threading.Thread(target=read, daemon=True)
    thread.start()
    thread.join(READY_SECONDS)
    try:
        port = json.loads(answer[0])["port"] if answer else None
    except (ValueError, KeyError, TypeError):
        return None
    return port if isinstance(port, int) else None


def find(run_folder: Path, run_id: uuid.UUID | str) -> ScreenId | None:
    """The screen of a window, if it has one and it is still there."""
    try:
        screen = ScreenId.model_validate_json(_file(run_folder, run_id).read_bytes())
    except (OSError, ValidationError):
        return None
    return screen if processes.state(screen.process) is Known.RUNNING else None


def stop(run_folder: Path, run_id: uuid.UUID | str) -> None:
    """End it, and with it whatever is still in the terminal."""
    with contextlib.suppress(OSError, ValidationError):
        screen = ScreenId.model_validate_json(_file(run_folder, run_id).read_bytes())
        processes.stop(screen.process, grace=2.0)
    _file(run_folder, run_id).unlink(missing_ok=True)


# ------------------------------------------------------------------ looking and typing


class Connection:
    """One viewer. ``frames`` ends when the screen is gone; what came last says whether the program is."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._reader, self._writer = reader, writer

    async def frames(self) -> AsyncIterator[wire.Frame]:
        while (frame := await wire.read(self._reader)) is not None:
            yield frame

    async def send(self, kind: bytes, content: bytes) -> None:
        for start in range(0, len(content), wire.LONGEST):
            self._writer.write(wire.pack(kind, content[start : start + wire.LONGEST]))
        await self._writer.drain()

    async def type(self, data: bytes) -> None:
        await self.send(wire.INPUT, data)

    async def paste(self, text: str) -> None:
        """At most one frame: what is longer comes from no human hand."""
        await self.send(wire.PASTE, text.encode()[: wire.LONGEST])

    async def press(self, key: Key) -> None:
        await self.send(wire.KEY, key.encode())

    async def resize(self, size: Size) -> None:
        await self.send(wire.SIZE, size.model_dump_json().encode())


@contextlib.asynccontextmanager
async def connect(screen: ScreenId, *, watch: bool = True) -> AsyncIterator[Connection]:
    """Raises ``OSError`` when it is gone."""
    reader, writer = await asyncio.open_connection("127.0.0.1", screen.port)
    try:
        writer.write(Greeting(token=screen.token, watch=watch).model_dump_json().encode() + b"\n")
        await writer.drain()
        yield Connection(reader, writer)
    finally:
        writer.close()
        with contextlib.suppress(OSError):
            await writer.wait_closed()
