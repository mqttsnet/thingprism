"""Knowing a process again, and ending exactly the ones we started.

A number is not enough: systems reuse it. A process is known by its number, the moment it started
and, where the tool can be asked, the directory it works with. Three answers are possible, and the
third matters: when the system does not say, the process counts as **unknown**, which is neither
"still running" nor "not ours", and nothing is ended or deleted on that ground.

Only processes we started (or found by the unique directory we gave them) are ever looked into.
Reading what other programs have open makes macOS ask the user for permission again and again.
"""

import contextlib
import enum
import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

import psutil
from pydantic import BaseModel

QUIET_SHARE = 0.08
"""Of one processor. An open window that waits for the user draws and listens, no more."""
CLOCK_SLACK_SECONDS = 2.0
"""macOS and Windows tell the start as wall-clock time, which shifts a little with clock changes."""


class Known(enum.StrEnum):
    RUNNING = "running"
    GONE = "gone"
    UNKNOWN = "unknown"


class ProcessId(BaseModel):
    """One process, for good: written to disk to find it again after a restart."""

    pid: int
    started: float
    """Seconds since 1970, as the system reports it."""


def identify(pid: int) -> ProcessId | None:
    """The identity of a running process, or None when there is none or the system does not say."""
    try:
        process = psutil.Process(pid)
        if process.status() == psutil.STATUS_ZOMBIE:
            return None
        return ProcessId(pid=pid, started=process.create_time())
    except psutil.Error:
        return None


def state(known: ProcessId) -> Known:
    try:
        process = psutil.Process(known.pid)
        if process.status() == psutil.STATUS_ZOMBIE:
            return Known.GONE
        started = process.create_time()
    except psutil.NoSuchProcess:
        return Known.GONE
    except (psutil.Error, OSError):
        return Known.UNKNOWN
    return Known.RUNNING if abs(started - known.started) <= CLOCK_SLACK_SECONDS else Known.GONE


def find_by_argument(argument: str, *, user: str | None = None) -> list[ProcessId] | None:
    """Main processes started with exactly this argument (``--user-data-dir=<our directory>``).

    Only command lines are read. A browser engine passes the argument on to its helpers, which carry
    ``--type=``; those are left out. None: the list of processes could not be read."""
    found: list[ProcessId] = []
    try:
        for process in psutil.process_iter(["pid", "cmdline", "create_time"]):
            words = process.info.get("cmdline") or []
            if argument in words and not any(w.startswith("--type=") for w in words):
                found.append(ProcessId(pid=process.info["pid"], started=process.info["create_time"] or 0.0))
    except psutil.Error:
        return None
    return found


def _apps(inside: Path) -> Iterator[tuple[ProcessId, list[str]]]:
    """Main processes whose program lies inside this folder, with their arguments. A browser engine's
    helpers carry ``--type=``, or are programs of their own called Helper on macOS."""
    root = str(inside)
    for process in psutil.process_iter(["pid", "cmdline", "exe", "create_time"]):
        words: list[str] = process.info.get("cmdline") or []
        program = _program(process.info)
        if not program.startswith(root) or "Helper" in program or any(w.startswith("--type=") for w in words):
            continue
        yield ProcessId(pid=process.info["pid"], started=process.info["create_time"] or 0.0), words


def _program(info: dict[str, Any]) -> str:
    return info.get("exe") or ""


def find_by_program(inside: Path) -> list[ProcessId] | None:
    """The user's own copy of a desktop app: started without a data directory of its own."""
    try:
        found = list(_apps(inside))
    except psutil.Error:
        return None
    return [known for known, words in found if not any(w.startswith("--user-data-dir") for w in words)]


def find_all_of(inside: Path) -> list[ProcessId] | None:
    """Every open copy of a desktop app, whatever data it was started with."""
    try:
        return [known for known, _words in _apps(inside)]
    except psutil.Error:
        return None


def _tree(known: ProcessId) -> list[psutil.Process]:
    """The process and what it started, or nothing when it is not the one we know."""
    if state(known) is not Known.RUNNING:
        return []
    with contextlib.suppress(psutil.Error):
        process = psutil.Process(known.pid)
        return [process, *process.children(recursive=True)]
    return []


def stop(
    known: ProcessId,
    *,
    grace: float = 10.0,
    ask: Callable[[psutil.Process], None] = lambda p: p.terminate(),
) -> Known:
    """End a tool: ask it first, so it can save, and only then its whole family for good.

    Returns what is known afterwards: ``GONE``, or ``UNKNOWN``/``RUNNING`` when it could not be ended."""
    before = state(known)
    if before is not Known.RUNNING:
        return before
    family = _tree(known)
    if not family:
        return state(known)
    leader = family[0]
    with contextlib.suppress(psutil.Error, OSError):
        ask(leader)
    _, left = psutil.wait_procs([leader], timeout=grace)
    # Helpers normally follow their leader. Those that stay are ended too: they would hold its
    # files, and the next start with another account would find them locked.
    rest = [p for p in family if _same_and_running(p)]
    if left or rest:
        _end(rest)
    return state(known)


def _same_and_running(process: psutil.Process) -> bool:
    # ``is_running`` compares the start time too, so a reused number is not taken for the helper.
    with contextlib.suppress(psutil.Error):
        return process.is_running() and process.status() != psutil.STATUS_ZOMBIE
    return False


def _end(processes: Iterable[psutil.Process]) -> None:
    waiting = list(processes)
    for process in waiting:
        with contextlib.suppress(psutil.Error):
            process.terminate()
    _, waiting = psutil.wait_procs(waiting, timeout=1.0)
    for process in waiting:
        with contextlib.suppress(psutil.Error):
            process.kill()
    psutil.wait_procs(waiting, timeout=3.0)


def is_quiet(known: ProcessId, seconds: float = 0.6) -> bool:
    """Whether the process and what it started have come to rest: hardly any computing for a moment.

    A program that is still loading computes, and on a busy computer it does so for long. The number
    of seconds since the start says nothing about that. One that is gone is quiet, too."""

    def used() -> tuple[int, float]:
        found = _tree(known)
        total = 0.0
        for process in found:
            with contextlib.suppress(psutil.Error):
                times = process.cpu_times()
                total += times.user + times.system
        return len(found), total

    started, (count, before) = time.monotonic(), used()
    time.sleep(seconds)
    now, after = used()
    # Another process has begun: the tool is still putting itself together.
    return now <= count and (after - before) / (time.monotonic() - started) < QUIET_SHARE


def wait_for(check: Callable[[], ProcessId | None], timeout: float, every: float = 0.1) -> ProcessId | None:
    """Look again and again until the process shows up."""
    deadline = time.monotonic() + timeout
    while True:
        found = check()
        if found is not None or time.monotonic() > deadline:
            return found
        time.sleep(every)
