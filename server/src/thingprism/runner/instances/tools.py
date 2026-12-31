"""Which official tools are on this computer, and where.

The user's own choice comes first and is checked, not trusted: a path chosen by hand may point at
the wrong program or at one that was removed.
"""

import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from pydantic import BaseModel

from thingprism.core.child_env import child_env
from thingprism.core.schemas import Reason
from thingprism.integrations.providers.base import Machine, OpenMode, Provider, ToolFailed
from thingprism.integrations.providers.common.run import command

from ..reasons import reason
from .shellpath import candidates, expand

VERSION = re.compile(r"\d+\.\d+(?:\.\d+)?(?:[-+.][0-9A-Za-z.]+)?")
VERSION_SECONDS = 15.0


class FoundTool(BaseModel):
    provider: str
    mode: OpenMode
    path: str
    version: str | None = None
    active_base_url: str | None = None
    active_model: str | None = None
    active_managed: bool = False
    active_config_path: str | None = None


def not_found(provider: Provider) -> ToolFailed:
    name = provider.descriptor.name
    return ToolFailed(reason("tool_not_found", tool=name))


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
        found = [folder / name for folder in machine.app_dirs for name in desktop.macos]
        return [path for path in found if path.is_dir()]
    if machine.system == "windows":
        found = [
            folder / name.replace("\\", os.sep) for folder in machine.app_dirs for name in desktop.windows
        ]
        return [path for path in found if path.is_file()]
    known: list[Path] = []
    for name in desktop.linux:
        path = expand(name, machine.home, machine.environ) if name.startswith(("/", "~")) else None
        path = path or machine.find_command(name)
        if path is not None and path.is_file():
            known.append(path)
    return known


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
        store = provider.desktop.windows_store if provider.desktop and mode is OpenMode.DESKTOP else ""
        if store and machine.system == "windows" and store_app(store) is not None:
            raise ToolFailed(reason("tool_store_only", tool=provider.descriptor.name))
        raise not_found(provider)
    return found[0]


def store_app(name: str) -> str | None:
    """The package of a Microsoft Store app, asked of Windows: its folder changes with every update."""
    if not re.fullmatch(r"[A-Za-z0-9.]+", name):
        return None
    ask = f"(Get-AppxPackage -Name '*{name}*' | Select-Object -First 1).PackageFamilyName"
    said = version_output(
        Path("powershell.exe"), ["-NoProfile", "-NonInteractive", "-Command", ask], child_env()
    )
    return said.strip() or None if said else None


def asker(provider: Provider, machine: Machine, program: Path, mode: OpenMode) -> Path | None:
    """The command line tool that reads the same directory as ``program``: the one the user installed,
    or the one inside the desktop app."""
    if mode is OpenMode.CLI:
        return program
    found = program_candidates(provider, machine)
    if found:
        return found[0]
    inside = provider.desktop.bundled_cli.get(machine.system) if provider.desktop else None
    if not inside:
        return None
    path = (program if machine.system == "macos" else program.parent) / inside
    return path if path.is_file() else None


def check(provider: Provider, mode: OpenMode, path: Path, machine: Machine) -> Reason | None:
    """What is wrong with a program chosen by hand, or None."""
    name = provider.descriptor.name
    if not path.is_absolute() or not path.exists():
        return reason("tool_path_missing")
    if mode is OpenMode.DESKTOP:
        ok = path.is_dir() and path.suffix == ".app" if machine.system == "macos" else path.is_file()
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


def app_version(path: Path) -> str | None:
    """From the bundle's description on macOS; elsewhere apps do not say without being started."""
    import plistlib

    try:
        with (path / "Contents" / "Info.plist").open("rb") as handle:
            value = plistlib.load(handle).get("CFBundleShortVersionString")
    except (OSError, plistlib.InvalidFileException, ValueError):
        return None
    return str(value)[:40] if value else None


def scan(
    providers: Sequence[Provider],
    machine: Machine,
    chosen: Mapping[str, str],
    version: Callable[[Path, Sequence[str], Mapping[str, str]], str | None] = version_output,
    *,
    backups: Path | None = None,
) -> list[FoundTool]:
    found: list[FoundTool] = []
    for provider in providers:
        for mode in provider.open_modes:
            try:
                path = locate(provider, mode, machine, chosen.get(f"{provider.id}:{mode}"))
            except ToolFailed:
                continue
            number = None
            active = None
            if mode is OpenMode.DESKTOP:
                number = app_version(path) if machine.system == "macos" else None
            elif provider.cli is not None:
                match = VERSION.search(version(path, provider.cli.version_args, machine.environ) or "")
                number = match.group() if match else None
                switcher = provider.cli.api_switch
                if switcher is not None and switcher.inspect is not None and backups is not None:
                    active = switcher.inspect(machine, backups)
            found.append(
                FoundTool(
                    provider=provider.id,
                    mode=mode,
                    path=str(path),
                    version=number,
                    active_base_url=active.base_url if active else None,
                    active_model=active.model if active else None,
                    active_managed=active.managed if active else False,
                    active_config_path=active.config_path if active else None,
                )
            )
    return found
