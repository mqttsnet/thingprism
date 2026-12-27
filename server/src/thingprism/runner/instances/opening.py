"""Opening one window: a command line tool in a terminal, or a desktop app.

Both end the same way, with the number of the process that really is the tool. A terminal does not
tell it, so the script writes it down; a desktop app hands its start over to another process, so
it is looked up by the directory it was given, which no other window has.
"""

import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from thingprism.integrations.providers.base import Machine, ToolFailed

from ..reasons import reason
from ..terminals import Run, choose, open_script
from . import process as processes
from . import scripts
from .process import ProcessId

TERMINAL_SECONDS = 60.0
"""A terminal that starts cold, and the user's answer to "may ThingPrism control it?"."""
APP_SECONDS = 60.0
SETTLE_SECONDS = 1.0
"""A tool that ends within this time has not opened a window."""

StartApp = Callable[[Sequence[str], Mapping[str, str] | None, Path], int | None]
"""``(command, environment, folder) -> process number``; None when a helper started it."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Window:
    run_id: str
    title: str
    program: Path
    args: Sequence[str]
    env: Mapping[str, str] = field(repr=False)
    working_dir: Path


def in_terminal(
    window: Window, folder: Path, machine: Machine, terminal: str | None, run: Run | None = None
) -> ProcessId:
    files = scripts.Files.of(folder, window.run_id, machine.system)
    chosen = choose(machine, terminal)
    scripts.write(
        files,
        system=machine.system,
        title=window.title,
        program=window.program,
        args=window.args,
        env=window.env,
        working_dir=window.working_dir,
    )
    try:
        open_script(chosen, files.script, machine, run)
        return _wait(files)
    except BaseException:
        files.remove()
        raise


def _wait(files: scripts.Files) -> ProcessId:
    deadline = time.monotonic() + TERMINAL_SECONDS
    seen: ProcessId | None = None
    settled = 0.0
    while True:
        ended = scripts.read_exit(files)
        if ended == "folder":
            raise ToolFailed(reason("working_dir_missing"))
        if ended is not None:
            raise ToolFailed(reason("tool_ended_early", exit_code=ended))
        if seen is None:
            pid = scripts.read_pid(files)
            seen = processes.identify(pid) if pid else None
            settled = time.monotonic() + SETTLE_SECONDS
        elif time.monotonic() > settled:
            return seen
        if time.monotonic() > deadline:
            raise ToolFailed(reason("window_not_shown"))
        time.sleep(0.05)


def cleanup(folder: Path, run_id: str, machine: Machine) -> str | None:
    """Remove the files of a run that is over. Returns its exit code, when it was noted."""
    files = scripts.Files.of(folder, run_id, machine.system)
    code = scripts.read_exit(files)
    files.remove()
    return code


def app(
    window: Window,
    machine: Machine,
    added: Mapping[str, str],
    data_argument: str | None,
    start: StartApp | None = None,
) -> ProcessId:
    """``added``: the variables that differ from the user's own. macOS starts apps through a system
    service that does not pass on an environment, so there exactly these are handed over."""
    start = start or start_app
    before = (
        {p.pid for p in processes.find_by_program(window.program) or []} if data_argument is None else set()
    )
    if machine.system == "macos":
        command = ["/usr/bin/open", "-n", "-a", str(window.program)]
        for name, value in sorted(added.items()):
            command += ["--env", f"{name}={value}"]
        pid = start([*command, "--args", *window.args], None, window.working_dir)
    else:
        pid = start([str(window.program), *window.args], window.env, window.working_dir)

    def look() -> ProcessId | None:
        if data_argument is not None:
            found = processes.find_by_argument(data_argument) or []
        else:
            found = [p for p in processes.find_by_program(window.program) or [] if p.pid not in before]
        if found:
            return min(found, key=lambda p: p.started)
        return processes.identify(pid) if pid else None

    found = processes.wait_for(look, APP_SECONDS)
    if found is None:
        raise ToolFailed(reason("window_not_shown"))
    time.sleep(SETTLE_SECONDS)
    if processes.state(found) is not processes.Known.GONE:
        return found
    # The first process may have been a starter that handed over to the real one.
    again = look()
    if again is None:
        raise ToolFailed(reason("tool_ended_early", exit_code="?"))
    return again


def start_app(command: Sequence[str], env: Mapping[str, str] | None, folder: Path) -> int | None:
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    try:
        process = subprocess.Popen(  # noqa: S603 - the official app the user installed
            command,
            env=dict(env) if env is not None else None,
            cwd=str(folder) if folder.is_dir() else None,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=sys.platform != "win32",
            creationflags=flags,
        )
    except OSError as exc:
        raise ToolFailed(reason("tool_not_started", tool=Path(command[0]).stem)) from exc
    if sys.platform != "darwin":
        return process.pid
    if process.wait(30) != 0:
        raise ToolFailed(reason("tool_not_started", tool=Path(command[3]).stem))
    return None
