"""Which official tools are on this computer, and where.

The user's own choice comes first and is checked, not trusted: a path chosen by hand may point at
the wrong program or at one that was removed.
"""

import os
import plistlib
import re
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from xml.parsers.expat import ExpatError

from pydantic import BaseModel

from thingprism.core.schemas import Reason
from thingprism.integrations.providers.base import Machine, OpenMode, Provider, ToolFailed
from thingprism.integrations.providers.common import npm
from thingprism.integrations.providers.common.run import command

from ..reasons import reason
from . import store
from .shellpath import candidates, expand

VERSION = re.compile(r"\d+\.\d+(?:\.\d+)?(?:[-+.][0-9A-Za-z.]+)?")
NUMBERS = re.compile(r"\d+(?:\.\d+)+")
VERSION_SECONDS = 15.0
InstalledBy = Literal["command", "app", "other"]
"""How a program came here. ``command``: the fixed command of its tool put it there, and upgrades it.
``app``: it is inside the vendor's desktop app, and is renewed with that. ``other``: in some other way."""


class FoundTool(BaseModel):
    provider: str
    mode: OpenMode
    path: str
    version: str | None = None
    installed_by: InstalledBy | None = None
    """Of a command line tool."""
    active_base_url: str | None = None
    active_model: str | None = None
    active_small_model: str | None = None
    active_managed: bool = False
    active_config_path: str | None = None
    takes_service: bool = False
    """This computer can open a window of it with an API key or the gateway (``LaunchSpec.service``). One
    with an earlier version passes over that, and would open the tool signed out."""


def name_of(provider: Provider, mode: OpenMode) -> str:
    """What people know the program as: a desktop app may have a name of its own."""
    desktop = provider.desktop if mode is OpenMode.DESKTOP else None
    return (desktop.name if desktop else "") or provider.descriptor.name


def not_found(provider: Provider, mode: OpenMode) -> ToolFailed:
    return ToolFailed(reason("tool_not_found", tool=name_of(provider, mode)))


def program_candidates(provider: Provider, machine: Machine) -> list[Path]:
    if provider.cli is None:
        return []
    return list(candidates(provider.cli.command, machine, provider.cli.folders))


def app_candidates(provider: Provider, machine: Machine) -> list[Path]:
    """Installed desktop apps, found by name in the folders for applications."""
    desktop = provider.desktop
    if desktop is None:
        return []
    if machine.system == "macos":
        found = [folder / name for name in desktop.macos for folder in machine.app_dirs]
        return [path for path in found if path.is_dir() and _is_the_one(provider, path)]
    if machine.system == "windows":
        found = [
            folder / name.replace("\\", os.sep) for folder in machine.app_dirs for name in desktop.windows
        ]
        there = [path for path in found if path.is_file()]
        if not there and desktop.windows_store is not None:
            there = [path for path in [store.program_of(desktop.windows_store)] if path is not None]
        return there
    known: list[Path] = []
    for name in desktop.linux:
        path = expand(name, machine.home, machine.environ) if name.startswith(("/", "~")) else None
        path = path or machine.find_command(name)
        if path is not None and path.is_file():
            known.append(path)
    return known


def _is_the_one(provider: Provider, app: Path) -> bool:
    """Whether a bundle on macOS is the app, and not another one that is called the same."""
    wanted = provider.desktop.macos_ids.get(app.name) if provider.desktop else None
    return wanted is None or _described(app).get("CFBundleIdentifier") == wanted


def locate(provider: Provider, mode: OpenMode, machine: Machine, chosen: str | None = None) -> Path:
    """The program to start. Raises ``ToolFailed`` (``tool_not_found``)."""
    if chosen:
        path = Path(chosen)
        if check(provider, mode, path, machine) is None:
            return path
    if mode is OpenMode.DESKTOP:
        found = app_candidates(provider, machine)
    else:
        found = program_candidates(provider, machine)
        for app in app_candidates(provider, machine) if not found else ():
            inside = asker(provider, machine, app, OpenMode.DESKTOP)
            found += [inside] if inside else []
    if not found:
        app = provider.desktop.windows_store if provider.desktop and mode is OpenMode.DESKTOP else None
        if app is not None and machine.system == "windows" and store.installed(app) is not None:
            raise ToolFailed(reason("tool_store_only", tool=name_of(provider, mode)))
        raise not_found(provider, mode)
    return found[0]


def asker(provider: Provider, machine: Machine, program: Path, mode: OpenMode) -> Path | None:
    """The command line tool that reads the same directory as ``program``: the one the user installed,
    or the one inside the desktop app."""
    if mode is OpenMode.CLI:
        return program
    found = program_candidates(provider, machine)
    if found:
        return found[0]
    return _inside(provider, machine, program)


def _inside(provider: Provider, machine: Machine, app: Path) -> Path | None:
    """The command line tool that came with a desktop app. Not with one of the Microsoft Store: what is in
    there runs only as part of the app."""
    if store.package_of(app) is not None:
        return None
    places = provider.desktop.bundled_cli.get(machine.system, ()) if provider.desktop else ()
    folder = app if machine.system == "macos" else app.parent
    paths = [folder / place for place in ((places,) if isinstance(places, str) else places)]
    return next((path for path in paths if path.is_file()), None)


Version = Callable[[Path, Sequence[str], Mapping[str, str]], str | None]


class Installers:
    """How the programs of this computer came here. npm is asked once where it puts things."""

    def __init__(self, machine: Machine, ask: Version | None = None) -> None:
        self._machine = machine
        self._ask = ask or version_output
        self._prefix: Path | None = None
        self._asked = False

    def of(self, provider: Provider, program: Path) -> InstalledBy:
        machine = self._machine
        if program in [_inside(provider, machine, app) for app in app_candidates(provider, machine)]:
            return "app"
        name = npm.package(provider.cli)
        if name is None or (prefix := self._npm()) is None:
            return "other"
        if npm.puts_there(program, name, prefix, machine.system) or self.former(provider, program):
            return "command"
        return "other"

    def former(self, provider: Provider, program: Path) -> bool:
        """It is the copy of npm from when the package had another name (``CliProgram.package_before``)."""
        name = provider.cli.package_before if provider.cli is not None else ""
        if not name or (prefix := self._npm()) is None:
            return False
        now = npm.package(provider.cli)
        if now is not None and npm.puts_there(program, now, prefix, self._machine.system):
            return False  # the old package is still there, but the command leads to the new one
        return npm.puts_there(program, name, prefix, self._machine.system)

    def _npm(self) -> Path | None:
        """The folder of the npm that would be started for an upgrade: with nvm every Node has its own."""
        if not self._asked:
            self._asked = True
            program = self._machine.find_command(npm.COMMAND)
            said = self._ask(program, ("prefix", "-g"), self._machine.environ) if program else None
            lines = [Path(line.strip()) for line in (said or "").splitlines() if line.strip()]
            self._prefix = next((path for path in lines if path.is_absolute() and path.is_dir()), None)
        return self._prefix


def check(provider: Provider, mode: OpenMode, path: Path, machine: Machine) -> Reason | None:
    """What is wrong with a program chosen by hand, or None."""
    name = name_of(provider, mode)
    if not path.is_absolute() or not path.exists():
        return reason("tool_path_missing")
    if mode is OpenMode.DESKTOP:
        is_app = path.is_dir() and path.suffix == ".app" and _is_the_one(provider, path)
        ok = is_app if machine.system == "macos" else path.is_file()
        return None if ok else reason("tool_path_invalid", tool=name)
    cli = provider.cli
    if cli is None or not path.is_file():
        return reason("tool_path_invalid", tool=name)
    said = version_output(path, cli.version_args, machine.environ)
    if said is None or (cli.says and cli.says.lower() not in f"{said} {path.name}".lower()):
        return reason("tool_path_invalid", tool=name)
    return None


def version_output(path: Path, args: Sequence[str], env: Mapping[str, str]) -> str | None:
    try:
        done = subprocess.run(  # noqa: S603 - a program of the user, asked for its version
            command(path, args),
            env=dict(env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=VERSION_SECONDS,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return (done.stdout + b"\n" + done.stderr).decode(errors="replace") if done.returncode == 0 else None


def version_of(path: Path, args: Sequence[str], env: Mapping[str, str]) -> tuple[int, ...]:
    """The version of a command line tool as numbers, to compare. Empty: it does not say."""
    found = NUMBERS.search(version_output(path, args, env) or "")
    return tuple(int(part) for part in found.group().split(".")) if found else ()


def app_version(path: Path) -> str | None:
    """From the bundle's description on macOS; elsewhere apps do not say without being started."""
    value = _described(path).get("CFBundleShortVersionString")
    return str(value)[:40] if value else None


def _described(app: Path) -> dict[str, Any]:
    """What a bundle on macOS says of itself; nothing when that cannot be read."""
    try:
        with (app / "Contents" / "Info.plist").open("rb") as handle:
            found = plistlib.load(handle)
    except (OSError, plistlib.InvalidFileException, ValueError, ExpatError):
        return {}
    return found if isinstance(found, dict) else {}


def scan(
    providers: Sequence[Provider],
    machine: Machine,
    chosen: Mapping[str, str],
    version: Version | None = None,
    *,
    backups: Path | None = None,
) -> list[FoundTool]:
    found: list[FoundTool] = []
    ask, installers = version or version_output, Installers(machine, version)
    for provider in providers:
        for mode in provider.opens_on(machine.system):
            try:
                path = locate(provider, mode, machine, chosen.get(f"{provider.id}:{mode}"))
            except ToolFailed:
                continue
            number = installed_by = None
            active, takes_service = None, False
            if mode is OpenMode.DESKTOP:
                package = store.package_of(path) if machine.system == "windows" else None
                number = package.version if package is not None else None
                if machine.system == "macos":
                    number = app_version(path)
            elif provider.cli is not None:
                match = VERSION.search(ask(path, provider.cli.version_args, machine.environ) or "")
                number = match.group() if match else None
                installed_by = installers.of(provider, path)
                switcher = provider.cli.api_switch
                takes_service = switcher is not None and switcher.in_window
                if switcher is not None and switcher.inspect is not None and backups is not None:
                    active = switcher.inspect(machine, backups)
            found.append(
                FoundTool(
                    provider=provider.id,
                    mode=mode,
                    path=str(path),
                    version=number,
                    installed_by=installed_by,
                    active_base_url=active.base_url if active else None,
                    active_model=active.model if active else None,
                    active_small_model=active.small_model if active else None,
                    active_managed=active.managed if active else False,
                    active_config_path=active.config_path if active else None,
                    takes_service=takes_service,
                )
            )
    return found
