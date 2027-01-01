"""``thingprism runner`` in the background, from the start of the computer on: for one without a screen, where
no app is opened that would do it.

With systemd it is a service of the user, without root. Where that is not to be had (most NAS, containers) it
is started right away, and the user is told which line has to run at the next start: what a system runs when
it starts is theirs to decide, and every NAS has its own place for it.
"""

import contextlib
import getpass
import os
import shutil
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import psutil

from thingprism.core.child_env import child_env
from thingprism.integrations.providers.common.files import write_atomic

from .instances import process as processes
from .instances.locks import Busy, held
from .instances.process import ProcessId

SERVICE = "thingprism.service"
LOCK, PROCESS, LOG = "runner", "runner.json", "runner.log"
NOT_CONNECTED = 2
"""The exit status of a runner that has no server to work for: starting it again would not help."""
STOP_SECONDS = 20.0

UNIT = """\
# Written by ThingPrism (thingprism connect). thingprism uninstall removes it.
[Unit]
Description=ThingPrism for this computer
After=network-online.target

[Service]
ExecStart="{program}" runner --dir "{root}"
Restart=always
RestartSec=10
RestartPreventExitStatus={not_connected}
# Only the runner itself: the windows it has opened go on while it is updated or started again.
KillMode=process

[Install]
WantedBy=default.target
"""


@dataclass(frozen=True, slots=True)
class Background:
    by: Literal["systemd", "itself"]
    lasting: bool
    """It goes on when nobody is signed in, and comes back after a restart."""
    log: Path | None = None


def unit_file() -> Path:
    """Where the manager of this user looks. What ``XDG_CONFIG_HOME`` says in a terminal it does not know."""
    return Path.home() / ".config" / "systemd" / "user" / SERVICE


def start(root: Path, program: Path) -> Background:
    """From now on, and after every restart as far as this system can be told to. Again is no harm: then it is
    started anew with the program that is there now."""
    if _has_systemd():
        text = UNIT.format(program=program, root=root, not_connected=NOT_CONNECTED)
        unit_file().parent.mkdir(parents=True, exist_ok=True)
        write_atomic(unit_file(), text.encode(), mode=0o644)
        _systemctl("daemon-reload")
        _stop_process(root)
        if _systemctl("enable", SERVICE) and _systemctl("restart", SERVICE):
            return Background("systemd", lasting=_lingers())
    _stop_process(root)
    return Background("itself", lasting=False, log=_start_process(root, program))


def stop(root: Path) -> bool:
    """And never again by itself, however it was started. ``False``: it could not be ended, and everything is
    left as it is."""
    service = unit_file().is_file()
    if service:
        _systemctl("disable", "--now", SERVICE)
    _stop_process(root)
    if is_running(root):
        if service:
            _systemctl("enable", "--now", SERVICE)
        return False
    if service:
        unit_file().unlink(missing_ok=True)
        _systemctl("daemon-reload")
    for name in (PROCESS, LOG):
        (_run(root) / name).unlink(missing_ok=True)
    return True


@contextlib.contextmanager
def working(root: Path) -> Iterator[None]:
    """Around the work of ``thingprism runner``: one at a time. It writes down which process it is, whoever
    started it (this module, systemd, the line that runs at boot, somebody in a terminal), so that it can be
    ended. Raises ``Busy``."""
    with held(run_folder(root), LOCK, wait=STOP_SECONDS):
        if (identity := processes.identify(os.getpid())) is not None:
            write_atomic(_run(root) / PROCESS, identity.model_dump_json().encode(), mode=0o600)
        try:
            yield
        finally:
            (_run(root) / PROCESS).unlink(missing_ok=True)


def is_running(root: Path) -> bool:
    """Whoever works for the servers of this computer holds the lock, however it was started."""
    if not _run(root).is_dir():
        return False
    try:
        with held(_run(root), LOCK):
            return False
    except Busy:
        return True


def in_a_terminal(root: Path) -> bool:
    """Somebody has started it in a terminal and looks at it there. It is theirs to end."""
    if not is_running(root) or (known := _process(root)) is None:
        return False
    try:
        return psutil.Process(known.pid).terminal() is not None
    except psutil.Error:
        return False


def _run(root: Path) -> Path:
    return root / "run"


def run_folder(root: Path) -> Path:
    _run(root).mkdir(parents=True, exist_ok=True)
    return _run(root)


# ------------------------------------------------------------------ systemd


def _environment() -> dict[str, str]:
    """Who came by ``su`` or ``sudo`` has a manager all the same, and only the way to it is missing."""
    env, place = child_env(), Path(f"/run/user/{os.getuid()}")
    if "XDG_RUNTIME_DIR" not in env and place.is_dir():
        env["XDG_RUNTIME_DIR"] = str(place)
    return env


def _call(*command: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(  # noqa: S603 - programs of the system, with words of our own
            command, env=_environment(), capture_output=True, text=True, timeout=30, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def _systemctl(*words: str) -> bool:
    done = _call("systemctl", "--user", *words)
    return done is not None and done.returncode == 0


def _has_systemd() -> bool:
    return os.name == "posix" and shutil.which("systemctl") is not None and _systemctl("show-environment")


def _lingers() -> bool:
    """A service of a user ends with their last session unless they linger. They may ask for that themselves
    on most systems; where they may not, an administrator has to."""
    user = getpass.getuser()
    _call("loginctl", "enable-linger", user)
    asked = _call("loginctl", "show-user", user, "--property=Linger", "--value")
    return asked is not None and asked.stdout.strip() == "yes"


# ------------------------------------------------------------------ without it


def _start_process(root: Path, program: Path) -> Path:
    log = _run(root) / LOG
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as out:
        log.chmod(0o600)
        started = subprocess.Popen(  # noqa: S603 - this very program
            [str(program), "runner", "--dir", str(root)],
            env=child_env(),
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=out,
            start_new_session=True,
        )
    if (identity := processes.identify(started.pid)) is not None:
        write_atomic(_run(root) / PROCESS, identity.model_dump_json().encode(), mode=0o600)
    return log


def _process(root: Path) -> ProcessId | None:
    try:
        return ProcessId.model_validate_json((_run(root) / PROCESS).read_bytes())
    except (OSError, ValueError):
        return None


def _stop_process(root: Path) -> None:
    """Only the runner. Its windows are its children, and go on."""
    if (known := _process(root)) is None:
        return
    with contextlib.suppress(psutil.Error):  # it is another user's, or takes too long
        if processes.state(known) is processes.Known.RUNNING:
            running = psutil.Process(known.pid)
            running.terminate()
            running.wait(STOP_SECONDS)
    if processes.state(known) is processes.Known.GONE:
        (_run(root) / PROCESS).unlink(missing_ok=True)
