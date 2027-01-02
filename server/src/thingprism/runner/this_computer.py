"""The computer this program runs on: the only place that looks at it instead of being told."""

import contextlib
import os
import platform
import threading
from collections.abc import Mapping
from pathlib import Path

from thingprism.core.child_env import child_env
from thingprism.integrations.providers.base import Machine

from .instances import shellpath


def this_machine(environ: Mapping[str, str] = os.environ) -> Machine:
    system = shellpath.current_system()
    home = Path.home()
    # On Windows Python gives the names of variables in capitals, whatever Windows itself calls them.
    env = child_env(shellpath.login_environment(home, environ, system))
    folders = {
        "macos": ["/Applications", str(home / "Applications"), "/System/Applications/Utilities"],
        "windows": [env.get("LOCALAPPDATA", "") + "\\Programs", env.get("PROGRAMFILES", "")],
        "linux": [],
    }[system]
    bare = Machine(system=system, home=home, environ=env)
    return Machine(
        system=system,
        home=home,
        environ=env,
        find_command=lambda name: shellpath.find_command(name, bare),
        app_dirs=tuple(Path(f) for f in folders if f),
    )


class ThisMachine:
    """Asked once: the login shell takes a moment, and its answer does not change while we run.
    ``forget`` has it asked again, after the user has installed something."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._machine: Machine | None = None

    def __call__(self) -> Machine:
        with self._lock:
            if self._machine is None:
                self._machine = this_machine()
            return self._machine

    def forget(self) -> None:
        with self._lock:
            self._machine = None


def describe_os() -> str:
    """``macOS 27.3``, ``Windows 11``, ``Ubuntu 24.04`` …"""
    system = platform.system()
    if system == "Darwin":
        return f"macOS {platform.mac_ver()[0]}".strip()
    if system == "Linux":
        with contextlib.suppress(OSError):
            return platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")[:80]
        return "Linux"
    return f"{system} {platform.release()}".strip()[:80]
