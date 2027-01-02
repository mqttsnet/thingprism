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

from thingprism.core.child_env import child_env
from thingprism.integrations.providers.base import Machine, StoreApp, ToolFailed

from ..reasons import reason
from ..screens import known as screens
from ..terminals import OURS, Run, choose, open_script
from . import process as processes
from . import scripts, store
from .process import ProcessId

NOT_STARTED = ("126", "127")
"""How a shell says that there is no such program, or that it may not be run."""
TERMINAL_SECONDS = 60.0
"""A terminal that starts cold, and the user's answer to "may ThingPrism control it?"."""
APP_SECONDS = 60.0
SETTLE_SECONDS = 1.0
"""A tool that ends within this time has not opened a window."""
LOADING_SECONDS = 20.0
"""How much longer it may take to load on a slow or busy computer before it counts as open anyway."""
EXIT_NOTE_SECONDS = 0.5
"""The script notes the exit code right after the tool has ended."""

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
    own_file: str | None = field(default=None, repr=False)


def in_terminal(
    window: Window,
    folder: Path,
    machine: Machine,
    terminal: str | None,
    run: Run | None = None,
    *,
    settle: float | None = None,
    ended_at_once: Callable[[], None] = lambda: None,
) -> ProcessId:
    """``settle``: how long it has to stay open to count as opened, see ``has_settled``.
    ``ended_at_once`` is called while our own terminal still has what the program said."""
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
        own=window.own_file,
    )
    try:
        if chosen.id == OURS.id:
            screens.start(chosen.command(files.script, machine), window.working_dir, folder, window.run_id)
        else:
            open_script(chosen, files.script, machine, run)
        return _wait(files, SETTLE_SECONDS if settle is None else settle)
    except BaseException as exc:
        files.remove()
        early = exc.reason if isinstance(exc, ToolFailed) and exc.reason.code == "tool_ended_early" else None
        if chosen.id == OURS.id:
            if early is not None:
                ended_at_once()
            screens.stop(folder, window.run_id)
        if early is not None and early.params.get("exit_code") in NOT_STARTED:
            raise ToolFailed(reason("tool_not_started", tool=window.program.stem)) from exc
        raise


def _wait(files: scripts.Files, settle: float) -> ProcessId:
    found = _appears(files)
    since = time.monotonic()
    while True:
        settled = has_settled(found, since, settle)
        # Asked afterwards: a program that has just ended is quiet, too.
        _check_exit(files)
        if processes.state(found) is processes.Known.GONE:
            time.sleep(EXIT_NOTE_SECONDS)
            _check_exit(files)
            raise ToolFailed(reason("tool_ended_early", exit_code="?"))  # closed with its terminal
        if settled:
            return found
        time.sleep(0.05)


def _appears(files: scripts.Files) -> ProcessId:
    deadline = time.monotonic() + TERMINAL_SECONDS
    while True:
        _check_exit(files)
        pid = scripts.read_pid(files)
        if pid and (found := processes.identify(pid)) is not None:
            return found
        if time.monotonic() > deadline:
            raise ToolFailed(reason("window_not_shown"))
        time.sleep(0.05)


def _check_exit(files: scripts.Files) -> None:
    ended = scripts.read_exit(files)
    if ended == "folder":
        raise ToolFailed(reason("working_dir_missing"))
    if ended is not None:
        raise ToolFailed(reason("tool_ended_early", exit_code=ended))


def has_settled(known: ProcessId, since: float, settle: float) -> bool:
    """Whether a program that appeared at ``since`` can be said to have opened.

    It has been there for ``settle`` seconds and has finished loading. The first alone is not enough:
    a tool that is about to give up ("not signed in") needs to load for that as well, and on a slow
    computer it is still at it when the time is over. It would count as open, a switch as done, and
    nobody would go back to the account that worked."""
    there = time.monotonic() - since
    if there < settle:
        return False
    return there > settle + LOADING_SECONDS or processes.is_quiet(known)


def cleanup(folder: Path, run_id: str, machine: Machine) -> str | None:
    """Remove the files of a run that is over. Returns its exit code, when it was noted."""
    files = scripts.Files.of(folder, run_id, machine.system)
    code = scripts.read_exit(files)
    files.remove()
    screens.stop(folder, run_id)
    return code


def app(
    window: Window,
    machine: Machine,
    added: Mapping[str, str],
    data_argument: str | None,
    start: StartApp | None = None,
    *,
    settle: float | None = None,
    store_app: StoreApp | None = None,
    folder: Path | None = None,
) -> ProcessId:
    """``added``: the variables that differ from the user's own. macOS starts apps through a system
    service that does not pass on an environment, so there exactly these are handed over. ``store_app``:
    what is known of the app in the Microsoft Store; ``folder``: for the script such a one needs."""
    start = start or start_app
    before = (
        {p.pid for p in processes.find_by_program(window.program) or []} if data_argument is None else set()
    )
    if machine.system == "macos":
        command = ["/usr/bin/open", "-n", "-a", str(window.program)]
        for name, value in sorted(added.items()):
            command += ["--env", f"{name}={value}"]
        pid = start([*command, "--args", *window.args], None, window.working_dir)
    elif (package := store.package_of(window.program)) and store_app is not None and folder is not None:
        pid = _from_the_store(window, package, store_app.app, folder)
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
    since, settle = time.monotonic(), SETTLE_SECONDS if settle is None else settle
    while True:
        settled = has_settled(found, since, settle)
        if processes.state(found) is processes.Known.GONE:
            break
        if settled:
            return found
        time.sleep(0.05)
    # The first process may have been a starter that handed over to the real one.
    again = look()
    if again is None:
        raise ToolFailed(reason("tool_ended_early", exit_code="?"))
    return again


def _from_the_store(window: Window, package: store.Package, app_id: str, folder: Path) -> int | None:
    files = scripts.Files.of(folder, window.run_id, "windows")
    scripts.write_app(
        files, program=window.program, args=window.args, env=window.env, working_dir=window.working_dir
    )
    try:
        if not store.hand_over(store.command(package, app_id, files.script)):
            raise ToolFailed(reason("tool_not_started", tool=window.program.stem))
        deadline = time.monotonic() + APP_SECONDS
        while (pid := scripts.read_pid(files)) is None and time.monotonic() < deadline:
            time.sleep(0.05)
        return pid
    finally:
        files.remove()


def start_app(command: Sequence[str], env: Mapping[str, str] | None, folder: Path) -> int | None:
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    try:
        process = subprocess.Popen(  # noqa: S603 - the official app the user installed
            command,
            env=dict(env) if env is not None else child_env(),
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
