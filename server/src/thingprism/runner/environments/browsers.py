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
    names, folders = MACOS, list(machine.app_dirs)
    if machine.system == "windows":
        roots = ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")
        names, folders = WINDOWS, [Path(machine.environ[r]) for r in roots if machine.environ.get(r)]
    return next((Browser(f / name) for name in names for f in folders if (f / name).exists()), None)
