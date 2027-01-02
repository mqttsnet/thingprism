"""Apps from the Microsoft Store, which Windows keeps as packages.

Such a program is not to be run by its path: Windows refuses it ("Access is denied"). Started by its name it
goes through a service of the system, which hands on no environment. What Microsoft documents for running
something as the app is ``Invoke-CommandInDesktopPackage``. It runs a small script of ours, and that starts
the app with exactly the environment and the arguments of this window (``scripts.write_app``).
``-PreventBreakaway`` keeps the app in its package; without it a program that another one starts is outside.

https://learn.microsoft.com/powershell/module/appx/invoke-commandindesktoppackage
It needs no administrator, and no developer mode since build 18922 of Windows 10.
"""

import re
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from thingprism.core.child_env import child_env
from thingprism.integrations.providers.base import StoreApp
from thingprism.integrations.providers.common.windows import quote_argument

from ..terminals.base import powershell_quoted

POWERSHELL = ("powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass")
"""The one that comes with Windows: the commands about packages are made for it."""
ASK_SECONDS = 20.0
START_SECONDS = 60.0
KNOWN_SECONDS = 15.0
"""How long an answer about what is installed is believed. An update puts the app into another folder."""
_FOLDER = re.compile(r"([A-Za-z0-9.-]+)_(\d+(?:\.\d+){1,3})_[A-Za-z0-9]+_[^_]*_([a-z0-9]{13})")
_NAME = re.compile(r"[A-Za-z0-9.-]{1,80}")


@dataclass(frozen=True, slots=True)
class Package:
    """One version of an app, as its folder is called: name, version, processor, and who made it."""

    name: str
    version: str
    family: str
    """What Windows calls the app over all versions."""


def package_of(program: Path) -> Package | None:
    """The package a program lies in, or None for one that was installed in the usual way."""
    for folder in program.parents:
        if found := _FOLDER.fullmatch(folder.name):
            name, version, maker = found.groups()
            return Package(name, version, f"{name}_{maker}")
    return None


Ask = Callable[[str], str | None]
_known: dict[str, tuple[float, Path | None]] = {}


def installed(app: StoreApp, ask: Ask | None = None) -> Path | None:
    """The folder of the newest version on this computer. Windows is asked; its own folder for packages
    cannot be looked into."""
    if not _NAME.fullmatch(app.package):
        return None
    at, folder = _known.get(app.package, (0.0, None))
    if not at or time.monotonic() - at > KNOWN_SECONDS:
        said = (ask or _ask)(
            f"Get-AppxPackage -Name '{app.package}' | Sort-Object {{ [version]$_.Version }} -Descending | "
            "Select-Object -First 1 -ExpandProperty InstallLocation"
        )
        folder = Path(said.strip()) if said and said.strip() else None
        _known[app.package] = time.monotonic(), folder
    return folder


def program_of(app: StoreApp, ask: Ask | None = None) -> Path | None:
    """What to start, where we know what it is called there."""
    folder = installed(app, ask) if app.programs else None
    paths = [folder / name.replace("\\", "/") for name in app.programs] if folder is not None else []
    return next((path for path in paths if path.is_file()), None)


def _ask(command: str) -> str | None:
    try:
        done = subprocess.run(  # noqa: S603 - our own words, see ``_NAME``
            [*POWERSHELL, "-Command", command],
            env=child_env(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=ASK_SECONDS,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.decode(errors="replace") if done.returncode == 0 else None


def command(package: Package, app_id: str, script: Path) -> list[str]:
    """Runs the script as the app. It has no window of its own."""
    words = (*POWERSHELL[1:], "-WindowStyle", "Hidden", "-File", str(script))
    inner = " ".join(quote_argument(word) for word in words)
    values = {"PackageFamilyName": package.family, "AppId": app_id, "Command": POWERSHELL[0], "Args": inner}
    given = " ".join(f"-{name} {powershell_quoted(value)}" for name, value in values.items())
    return [
        *POWERSHELL,
        "-Command",
        f"$ErrorActionPreference = 'Stop'; Invoke-CommandInDesktopPackage {given} -PreventBreakaway",
    ]


def hand_over(words: Sequence[str]) -> bool:
    """Whether Windows has taken it. The app itself appears a moment later."""
    try:
        done = subprocess.run(  # noqa: S603 - see ``command``
            words,
            env=child_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=START_SECONDS,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def own_data(package: Package, place: str) -> str:
    """Where such an app really has what it writes to ``%APPDATA%``."""
    there = f"%LOCALAPPDATA%\\Packages\\{package.family}\\LocalCache\\Roaming"
    return place.replace("%APPDATA%", there, 1)
