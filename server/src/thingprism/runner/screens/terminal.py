"""A pseudo terminal with a program in it: on macOS and Linux with the standard library, on Windows with
ConPTY through ``pywinpty``, where that is installed."""

import contextlib
import os
import signal
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from thingprism.integrations.providers.base import Machine

from .wire import Size


class PseudoTerminal(Protocol):
    def read(self) -> bytes:
        """What the program wrote; blocks. Empty: it is over."""
        ...

    def write(self, data: bytes) -> None: ...

    def resize(self, size: Size) -> None: ...

    def close(self) -> None:
        """The terminal goes away, which the program hears as a hangup, as when a window is closed."""
        ...


def available() -> bool:
    if sys.platform != "win32":
        return True
    try:
        import winpty  # type: ignore[import-not-found]  # noqa: F401
    except ImportError:
        return False
    return True


def shell(script: Path, machine: Machine) -> list[str]:
    """The command that runs a window's script (``instances.scripts``)."""
    if machine.system == "windows":
        return ["powershell.exe", "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    return ["/bin/sh", str(script)]


def open_terminal(command: Sequence[str], folder: Path, size: Size) -> PseudoTerminal:
    if sys.platform == "win32":
        return _Windows(command, folder, size)
    return _Posix(command, folder, size)


class _Posix:
    def __init__(self, command: Sequence[str], folder: Path, size: Size) -> None:
        import pty

        pid, self._fd = pty.fork()
        if pid == 0:  # the child: nothing but becoming the program
            try:
                os.chdir(folder)
                os.execvp(command[0], list(command))  # noqa: S606 - our own script
            except OSError:
                os._exit(127)
        self.pid = pid
        self.resize(size)

    def read(self) -> bytes:
        try:
            return os.read(self._fd, 65536)
        except OSError:  # Linux says so when the last program has closed the terminal
            return b""

    def write(self, data: bytes) -> None:
        while data:
            data = data[os.write(self._fd, data) :]

    def resize(self, size: Size) -> None:
        import fcntl
        import struct
        import termios

        with contextlib.suppress(OSError):
            fcntl.ioctl(self._fd, termios.TIOCSWINSZ, struct.pack("HHHH", size.rows, size.cols, 0, 0))

    def close(self) -> None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(self.pid, signal.SIGHUP)
        with contextlib.suppress(OSError):
            os.close(self._fd)
        with contextlib.suppress(ChildProcessError):
            os.waitpid(self.pid, os.WNOHANG)


class _Windows:  # pragma: no cover - needs Windows
    def __init__(self, command: Sequence[str], folder: Path, size: Size) -> None:
        import subprocess

        from winpty import PtyProcess  # type: ignore[import-not-found]

        line = subprocess.list2cmdline(list(command))
        self._process = PtyProcess.spawn(line, cwd=str(folder), dimensions=(size.rows, size.cols))
        self.pid = int(self._process.pid)

    def read(self) -> bytes:
        try:
            return self._process.read(65536).encode("utf-8", "replace")
        except EOFError:
            return b""

    def write(self, data: bytes) -> None:
        self._process.write(data.decode("utf-8", "replace"))

    def resize(self, size: Size) -> None:
        self._process.setwinsize(size.rows, size.cols)

    def close(self) -> None:
        self._process.close(force=True)
