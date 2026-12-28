"""Keeping this computer awake while a window of ours is working.

By what each system offers for it, and nothing is changed in its settings: ``caffeinate`` on macOS,
``SetThreadExecutionState`` on Windows, ``systemd-inhibit`` on Linux where it is there. The screen may go
dark, and somebody who sends the computer to sleep still does. What holds it is bound to this process: if
that dies, however it dies, the computer sleeps as before.

Only while a tool is in the middle of something. An open window with nothing to do holds nothing, and
neither does one whose tool does not tell what it is doing. On battery nothing is held at all.
"""

import contextlib
import ctypes
import logging
import os
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Sequence
from typing import Any, Literal, Protocol

import psutil

from thingprism.core.child_env import child_env
from thingprism.integrations.providers.base import Activity, Machine

log = logging.getLogger("thingprism.runner")

LINGER_SECONDS = 60.0
"""A tool pauses between two steps. Let go at once, a computer nobody has touched for hours would fall
asleep in that moment."""
ASKED_SECONDS = 600.0
"""A tool that asks for approval waits for a person, who may be elsewhere: asleep, the computer would not
hear the answer. But an open question does not keep it awake all night."""
POWER_EVERY_SECONDS = 15.0
AGAIN_AFTER_SECONDS = 600.0
"""When the system's program ended by itself, as it does where there is no such service."""

AwakeState = Literal["off", "idle", "battery", "holding", "unavailable"]


class Hold(Protocol):
    def begin(self) -> bool: ...

    def lasts(self) -> bool:
        """Whether it still holds. It may have ended by itself."""
        ...

    def end(self) -> None: ...


class Awake:
    def __init__(
        self,
        machine: Callable[[], Machine],
        *,
        hold: Hold | None = None,
        on_mains: Callable[[], bool] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._machine = machine
        self._hold = hold
        self._on_mains = on_mains or plugged_in
        self._clock = clock
        self._lock = threading.Lock()
        self._wanted: dict[str, bool] = {}
        self._worked_at: float | None = None
        self._power: tuple[float, bool] | None = None
        self._failed_at: float | None = None
        self._holding = False
        self.state: AwakeState = "off"

    def want(self, who: str, on: bool) -> None:
        """What a server has set for this computer. Where several have a say, each may say no."""
        with self._lock:
            self._wanted[who] = on

    def look(self, activity: Activity) -> None:
        """Called every few seconds with what the busiest window is doing right now."""
        with self._lock:
            now = self._clock()
            if activity is Activity.BUSY:
                self._worked_at = now
            state = self._judge(now, ASKED_SECONDS if activity is Activity.WAITING else LINGER_SECONDS)
            if state == "holding" and not self._keep(now):
                state = "unavailable"
            if state != "holding":
                self._let_go()
            self.state = state

    def stop(self) -> None:
        with self._lock:
            self._let_go()
            self.state = "off"

    def _judge(self, now: float, seconds: float) -> AwakeState:
        if not self._wanted or not all(self._wanted.values()):
            return "off"
        if self._worked_at is None or now - self._worked_at > seconds:
            self._worked_at = None  # over is over: a question that comes later does not bring it back
            return "idle"
        if self._failed_at is not None and now - self._failed_at < AGAIN_AFTER_SECONDS:
            return "unavailable"
        if self._power is None or now - self._power[0] >= POWER_EVERY_SECONDS:
            self._power = now, self._on_mains()
        return "holding" if self._power[1] else "battery"

    def _keep(self, now: float) -> bool:
        if self._holding:
            if self._hold is not None and self._hold.lasts():
                return True
            self._holding = False  # it has ended by itself, and once more at once would only end again
        else:
            self._hold = self._hold or hold_for(self._machine())
            self._holding = self._hold is not None and self._hold.begin()
        if not self._holding:
            self._failed_at = now
            log.info("this computer cannot be kept awake")
        return self._holding

    def _let_go(self) -> None:
        if self._holding and self._hold is not None:
            self._hold.end()
        self._holding = False


def plugged_in() -> bool:
    """Whether it runs on mains power. A computer without a battery does, and so does one that does not
    tell."""
    try:
        battery = psutil.sensors_battery()
    except Exception:
        return True
    return battery is None or battery.power_plugged is not False


# ------------------------------------------------------------------ each system's way


def hold_for(machine: Machine) -> Hold | None:
    pid = str(os.getpid())
    if machine.system == "macos":
        return Command(("/usr/bin/caffeinate", "-i", "-w", pid))
    if machine.system == "windows":
        return ExecutionState()
    inhibit = machine.find_command("systemd-inhibit")
    if inhibit is None:
        return None
    # It holds for as long as the command it was given runs, and that one runs for as long as we do.
    why = ("--what=idle", "--who=ThingPrism", "--why=A window is working", "--mode=block")
    return Command((str(inhibit), *why, "tail", f"--pid={pid}", "-f", "/dev/null"))


class Command:
    """A program of the system that keeps it awake while it runs."""

    def __init__(self, args: Sequence[str]) -> None:
        self._args = tuple(args)
        self._process: subprocess.Popen[bytes] | None = None

    def begin(self) -> bool:
        try:
            self._process = subprocess.Popen(  # noqa: S603 - a program of the system, with our own words
                self._args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env=child_env(), start_new_session=True,
            )  # fmt: skip
        except OSError:
            return False
        return True

    def lasts(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def end(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        for number in (signal.SIGTERM, getattr(signal, "SIGKILL", signal.SIGTERM)):
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(process.pid, number)  # with the command it was given
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(2)
                return


CONTINUOUS, SYSTEM_REQUIRED = 0x80000000, 0x00000001


class ExecutionState:
    """Windows keeps it per thread, and forgets it with the thread. So one thread does nothing else."""

    def __init__(self, tell: Callable[[int], int] | None = None) -> None:
        self._tell = tell or _tell_windows
        self._over = threading.Event()
        self._thread: threading.Thread | None = None

    def begin(self) -> bool:
        self._over = over = threading.Event()
        ready, taken = threading.Event(), [False]

        def hold() -> None:
            taken[0] = self._tell(CONTINUOUS | SYSTEM_REQUIRED) != 0
            ready.set()
            if taken[0]:
                over.wait()
                self._tell(CONTINUOUS)

        self._thread = threading.Thread(target=hold, name="awake", daemon=True)
        self._thread.start()
        ready.wait(5)
        return taken[0]

    def lasts(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def end(self) -> None:
        self._over.set()
        if self._thread is not None:
            self._thread.join(2)


def _tell_windows(state: int) -> int:
    windll: Any = getattr(ctypes, "windll")  # noqa: B009 - it is there on Windows only
    return int(windll.kernel32.SetThreadExecutionState(ctypes.c_uint(state)))
