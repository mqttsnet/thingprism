"""Finding a command the way the user's terminal does.

A program started from an icon does not know the folders the user added in their shell settings,
and most of these tools are installed exactly there. So the login shell is asked once for its
environment; after that the usual folders are searched; and when nothing is found the user is
asked. The shell is asked with a time limit and without a terminal: settings that wait for an
answer or print a greeting must not hold anything up.
"""

import contextlib
import logging
import os
import re
import secrets
import signal
import subprocess
import sys
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path

from thingprism.integrations.providers.base import Machine, System

log = logging.getLogger("thingprism.runner")
SHELL_SECONDS = 10.0
FOLDERS: dict[System, tuple[str, ...]] = {
    "macos": (
        "~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin", "~/.npm-global/bin", "~/.bun/bin",
        "~/.volta/bin", "~/.cargo/bin", "~/.asdf/shims", "~/.local/share/mise/shims", "~/Library/pnpm",
        "~/.nvm/versions/node/*/bin", "~/.local/share/fnm/node-versions/*/installation/bin",
        "~/Library/Application Support/fnm/node-versions/*/installation/bin", "/usr/bin",
    ),
    "linux": (
        "~/.local/bin", "/usr/local/bin", "~/.npm-global/bin", "~/.bun/bin", "~/.volta/bin",
        "~/.cargo/bin", "~/.asdf/shims", "~/.local/share/mise/shims", "~/.local/share/pnpm",
        "~/.nvm/versions/node/*/bin", "~/.local/share/fnm/node-versions/*/installation/bin",
        "/home/linuxbrew/.linuxbrew/bin", "/snap/bin", "/usr/bin",
    ),
    "windows": (
        "%APPDATA%/npm", "%LOCALAPPDATA%/pnpm", "%LOCALAPPDATA%/Volta/bin", "~/.local/bin", "~/.bun/bin",
        "~/scoop/shims", "%PROGRAMFILES%/nodejs", "%LOCALAPPDATA%/Microsoft/WinGet/Links",
    ),
}  # fmt: skip
SESSION = (
    "USER", "LOGNAME", "SHELL", "LANG", "TMPDIR", "PATH", "SSH_AUTH_SOCK", "DISPLAY", "WAYLAND_DISPLAY",
    "XDG_RUNTIME_DIR", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS", "XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE",
    "WSL_DISTRO_NAME", "WSL_INTEROP",
)  # fmt: skip
"""What the desktop session gives every program and no shell setting could restore."""
ENDINGS = (".exe", ".cmd", ".bat")


def current_system() -> System:
    return {"darwin": "macos", "win32": "windows"}.get(sys.platform, "linux")  # type: ignore[return-value]


def login_environment(home: Path, base: Mapping[str, str], system: System) -> dict[str, str]:
    """The environment of the user's login shell. ``base`` when it cannot be had: on Windows, where
    every program gets the user's settings anyway, or when the shell does not answer."""
    if system == "windows":
        return dict(base)
    shell = base.get("SHELL") or ("/bin/zsh" if system == "macos" else "/bin/sh")
    mark = f"TP{secrets.token_hex(8)}"
    start = {k: v for k, v in base.items() if k in SESSION}
    start |= {"HOME": str(home), "TERM": "dumb", "DISABLE_AUTO_UPDATE": "true"}
    command = f"printf '%s' {mark}; /usr/bin/env -0; printf '%s' {mark}"
    # Interactive too: many people set their path in .zshrc or .bashrc.
    for flags in (["-l", "-i", "-c"], ["-l", "-c"]):
        output = _ask([shell, *flags, command], start)
        if output is None:
            continue
        found = _between(output, mark)
        if found.get("PATH"):
            return start | found
    log.warning("The login shell %s did not tell its environment; using this program's own", shell)
    return dict(base)


def _ask(command: Sequence[str], env: Mapping[str, str]) -> bytes | None:
    try:
        process = subprocess.Popen(  # noqa: S603 - the user's own shell
            command,
            env=dict(env),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,  # its own group: job control cannot stop us, and it can be ended whole
        )
    except OSError:
        return None
    try:
        return process.communicate(timeout=SHELL_SECONDS)[0]
    except subprocess.TimeoutExpired:
        with contextlib.suppress(OSError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        return None


def _between(output: bytes, mark: str) -> dict[str, str]:
    """The variables between the two marks; greetings before and after are ignored."""
    parts = output.split(mark.encode())
    if len(parts) < 3:
        return {}
    found: dict[str, str] = {}
    for entry in parts[1].split(b"\0"):
        name, equals, value = entry.decode(errors="surrogateescape").partition("=")
        if equals and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            found[name] = value
    for name in ("_", "SHLVL", "PWD", "OLDPWD", "TERM"):
        found.pop(name, None)
    return found


def expand(folder: str, home: Path, environ: Mapping[str, str]) -> Path | None:
    """``~`` and ``%NAME%`` of the given computer, not of this process."""
    if folder.startswith("~"):
        folder = str(home) + folder[1:]
    missing = False

    def value(match: re.Match[str]) -> str:
        nonlocal missing
        found = environ.get(match.group(1))
        missing = missing or not found
        return found or ""

    folder = re.sub(r"%(\w+)%", value, folder)
    return None if missing else Path(folder)


def candidates(name: str, machine: Machine, extra: Sequence[str] = ()) -> Iterator[Path]:
    """Every place the command is found in, best first: the user's path, then the usual folders."""
    seen: set[str] = set()
    windows = machine.system == "windows"
    if name.startswith("~/") or Path(name).is_absolute():  # not a name to look for, but a place
        whole = expand(name, machine.home, machine.environ)
        if whole is not None and whole.is_file() and (windows or os.access(whole, os.X_OK)):
            yield whole
        return
    path = machine.environ.get("PATH") or machine.environ.get("Path") or ""
    folders = [Path(part) for part in path.split(";" if windows else ":") if part]
    for pattern in (*extra, *FOLDERS[machine.system]):
        folder = expand(pattern, machine.home, machine.environ)
        if folder is None:
            continue
        if "*" in pattern:
            index = next(i for i, part in enumerate(folder.parts) if "*" in part)
            # The newest version last by name: node versions sort well enough for a fallback.
            folders += sorted(
                Path(*folder.parts[:index]).glob(str(Path(*folder.parts[index:]))), reverse=True
            )
        else:
            folders.append(folder)
    for folder in folders:
        for file in [folder / f"{name}{ending}" for ending in ENDINGS] if windows else [folder / name]:
            if str(file) not in seen and file.is_file() and (windows or os.access(file, os.X_OK)):
                seen.add(str(file))
                yield file


def find_command(name: str, machine: Machine, extra: Sequence[str] = ()) -> Path | None:
    return next(candidates(name, machine, extra), None)
