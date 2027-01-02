"""The browsers of this computer that can keep accounts apart: Chrome, Edge and Chromium.

They are the user's own programs. Only a profile directory of ours is ever used with them; the everyday
one is not opened and not looked at.
"""

from dataclasses import dataclass
from pathlib import Path

from thingprism.integrations.providers.base import Machine

MACOS = ("Google Chrome.app", "Microsoft Edge.app", "Chromium.app")
WINDOWS = (
    "Google/Chrome/Application/chrome.exe",
    "Microsoft/Edge/Application/msedge.exe",
    "Chromium/Application/chrome.exe",
)
LINUX = (
    "google-chrome",
    "google-chrome-stable",
    "microsoft-edge",
    "microsoft-edge-stable",
    "chromium",
    "chromium-browser",
)


@dataclass(frozen=True, slots=True)
class Browser:
    program: Path
    """On macOS the bundle, elsewhere the program."""

    @property
    def executable(self) -> Path:
        if self.program.suffix != ".app":
            return self.program
        return self.program / "Contents" / "MacOS" / self.program.stem


def find(machine: Machine) -> Browser | None:
    if machine.system == "linux":
        found = (machine.find_command(name) for name in LINUX)
        return next((Browser(path) for path in found if path is not None), None)
    if machine.system == "windows":
        return next((Browser(path) for name in WINDOWS if (path := _on_windows(machine, name))), None)
    apps = (folder / name for name in MACOS for folder in machine.app_dirs)
    return next((Browser(path) for path in apps if path.exists()), None)


def installed(machine: Machine, program: str) -> Path | None:
    """One browser on Windows by the name of its program, such as ``msedge.exe``."""
    names = (name for name in WINDOWS if name.endswith(f"/{program}"))
    return next((path for name in names if (path := _on_windows(machine, name))), None)


def _on_windows(machine: Machine, name: str) -> Path | None:
    # In capitals: to Windows that is the same, and Python gives all names so.
    roots = (machine.environ.get(root) for root in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"))
    return next((path for root in roots if root and (path := Path(root) / name).exists()), None)
