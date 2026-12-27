"""Running an official program and always getting rid of it again.

The programs start helpers of their own (a Node wrapper, a browser opener). Killing only the direct
child would leave those behind, still holding the pipes, so every program gets a process group of
its own and is ended as a group.
"""

import contextlib
import os
import signal
import subprocess
import sys
import threading
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

from thingprism.core.child_env import child_env

from ..base import ToolCall, ToolFailed
from ..reasons import reason
from .windows import shim_command

WINDOWS = sys.platform == "win32"
KILL_AFTER_SECONDS = 3.0
KEEP_LINES = 200
"""How much of a program's output is kept for the log."""


def command(program: Path, args: Sequence[str]) -> list[str] | str:
    """What to give ``Popen``. Windows runs ``.cmd`` files only through the command processor, which
    needs its own quoting (a string there, a list everywhere else)."""
    if WINDOWS and program.suffix.lower() in (".cmd", ".bat"):
        return shim_command(program, args)
    return [str(program), *args]


def spawn(
    program: Path,
    args: Sequence[str],
    *,
    env: Mapping[str, str],
    tool: str,
    cwd: Path | None = None,
    stdin: int = subprocess.PIPE,
) -> subprocess.Popen[bytes]:
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    try:
        return subprocess.Popen(  # noqa: S603 - the program is the official tool the user installed
            command(program, args),
            env=dict(env),
            cwd=str(cwd) if cwd else None,
            stdin=stdin,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=not WINDOWS,
            creationflags=flags,
        )
    except FileNotFoundError:
        raise ToolFailed(reason("tool_not_found", tool=tool)) from None
    except OSError as exc:
        raise ToolFailed(reason("tool_not_started", tool=tool)) from exc


def end_tree(process: subprocess.Popen[bytes], *, grace: float = KILL_AFTER_SECONDS) -> None:
    """End the program and everything it started: politely first, then for good."""
    if sys.platform == "win32":
        if process.poll() is None:
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                subprocess.run(  # noqa: S603
                    ["taskkill", "/T", "/F", "/PID", str(process.pid)],  # noqa: S607
                    env=child_env(),
                    capture_output=True,
                    timeout=10,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(grace)
        return
    # The group outlives its leader while a helper runs, so signal it even when the leader is gone.
    for number, wait in ((signal.SIGTERM, grace), (signal.SIGKILL, grace)):
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, number)
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(wait)
            if not _group_alive(process.pid):
                return


def _group_alive(group: int) -> bool:
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


@dataclass(slots=True)
class Finished:
    code: int
    out: str = field(repr=False)
    err: str = field(repr=False)


def run(
    call: ToolCall, args: Sequence[str], *, stdin: str | None = None, cwd: Path | None = None
) -> Finished:
    """Run to the end. Raises ``ToolFailed`` when it cannot start or takes longer than the call allows."""
    process = spawn(call.program, args, env=call.env, tool=call.tool, cwd=cwd or call.homes.used)
    try:
        out, err = process.communicate((stdin or "").encode(), timeout=call.timeout)
    except subprocess.TimeoutExpired:
        end_tree(process)
        raise ToolFailed(reason("tool_timeout", tool=call.tool)) from None
    except BaseException:
        end_tree(process)
        raise
    return Finished(process.returncode, out.decode(errors="replace"), err.decode(errors="replace"))


class Output:
    """Reads a program's output line by line on threads, keeping the last lines for the log."""

    def __init__(self, process: subprocess.Popen[bytes], on_line: Callable[[str], None]) -> None:
        self.lines: deque[str] = deque(maxlen=KEEP_LINES)
        self._on_line = on_line
        self._threads = [
            threading.Thread(target=self._read, args=(stream,), daemon=True)
            for stream in (process.stdout, process.stderr)
            if stream is not None
        ]
        for thread in self._threads:
            thread.start()

    def _read(self, stream: IO[bytes]) -> None:
        with contextlib.suppress(ValueError, OSError):  # closed while reading
            for raw in iter(stream.readline, b""):
                line = raw.decode(errors="replace").rstrip("\r\n")
                self.lines.append(line)
                self._on_line(line)

    def join(self, timeout: float = 2.0) -> None:
        for thread in self._threads:
            thread.join(timeout)
