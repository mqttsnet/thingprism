"""Opening a terminal window that runs one script, on every system."""

import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from thingprism.core.child_env import child_env
from thingprism.integrations.providers.base import Machine, ToolFailed

from ..reasons import reason
from ..screens import terminal as in_a_terminal
from . import linux, macos, windows
from .base import Terminal

OPEN_SECONDS = 20.0
ALL = {"macos": macos.TERMINALS, "linux": linux.TERMINALS, "windows": windows.TERMINALS}

Run = Callable[[Sequence[str]], None]

OURS = Terminal("thingprism", "ThingPrism", lambda _machine: in_a_terminal.available(), in_a_terminal.shell)
"""The window appears in ThingPrism itself (``runner.screens``). Last in the list: the first choice only
where there is no other, on a server or in a container."""


def available(machine: Machine) -> list[Terminal]:
    """The terminals of this computer; the first is used unless the user chose another."""
    return [t for t in (*ALL[machine.system], OURS) if t.installed(machine)]


def choose(machine: Machine, wanted: str | None) -> Terminal:
    """The user's choice, or the first one when it is gone (uninstalled since it was chosen)."""
    found = available(machine)
    if not found:
        raise ToolFailed(reason("no_terminal"))
    return next((t for t in found if t.id == wanted), found[0])


def open_script(terminal: Terminal, script: Path, machine: Machine, run: Run | None = None) -> None:
    (run or start)(terminal.command(script, machine))


def start(command: Sequence[str]) -> None:
    """Start a terminal and let it go: it must live on when this program ends."""
    if sys.platform == "win32":
        flags = subprocess.CREATE_NEW_CONSOLE | subprocess.CREATE_NEW_PROCESS_GROUP
        quiet = None  # a console program without its console's streams would end at once
    else:
        flags, quiet = 0, subprocess.DEVNULL
    helper = sys.platform == "darwin"
    try:
        process = subprocess.Popen(  # noqa: S603 - built in this package
            command,
            env=child_env(),
            stdin=quiet,
            stdout=quiet,
            stderr=subprocess.PIPE if helper else quiet,
            start_new_session=sys.platform != "win32",
            creationflags=flags,
        )
    except OSError as exc:
        raise ToolFailed(reason("terminal_not_opened")) from exc
    if not helper:
        return
    # On macOS these are helpers (``open``, ``osascript``) that end at once and say what went wrong.
    try:
        _, said = process.communicate(timeout=OPEN_SECONDS)
    except subprocess.TimeoutExpired:
        return  # waiting for the user to allow it
    if process.returncode == 0:
        return
    text = said.decode(errors="replace")
    if "-1743" in text or "not allowed" in text.lower():
        raise ToolFailed(reason("terminal_not_allowed"))
    raise ToolFailed(reason("terminal_not_opened"))
