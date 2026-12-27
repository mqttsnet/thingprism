"""Bringing a window to the front.

Best effort: where the system does not let one program raise another's window, the answer is False
and the user is told to click it. No permission is ever asked for this.
"""

import contextlib
import shutil
import subprocess
import sys
from collections.abc import Iterator

import psutil

from thingprism.core.child_env import child_env
from thingprism.integrations.providers.base import System

SECONDS = 10.0
RAISE_ON_MACOS = """ObjC.import('AppKit');
function run(argv) {
  for (const pid of argv) {
    const app = $.NSRunningApplication.runningApplicationWithProcessIdentifier(Number(pid));
    if (!app.isNil() && app.activationPolicy === 0) {
      app.activateWithOptions($.NSApplicationActivateAllWindows);
      return 'raised';
    }
  }
  return '';
}"""


def ancestors(pid: int) -> Iterator[int]:
    """The process, then its parents: a command line tool's window belongs to its terminal."""
    with contextlib.suppress(psutil.Error):
        process = psutil.Process(pid)
        yield pid
        for parent in process.parents():
            if parent.pid > 1:
                yield parent.pid


def bring_to_front(pid: int, system: System) -> bool:
    pids = list(ancestors(pid))
    if not pids:
        return False
    if system == "macos":
        return "raised" in _run(
            ["/usr/bin/osascript", "-l", "JavaScript", "-e", RAISE_ON_MACOS, *map(str, pids)]
        )
    if system == "windows":
        return _windows(pids)
    tool = shutil.which("xdotool")  # X11 only; Wayland leaves raising windows to the user
    if tool is None:
        return False
    for each in pids:
        found = _run([tool, "search", "--onlyvisible", "--pid", str(each)]).split()
        if found:
            _run([tool, "windowactivate", found[-1]])
            return True
    return False


def _run(command: list[str]) -> str:
    try:
        done = subprocess.run(  # noqa: S603 - fixed programs, process numbers as arguments
            command, env=child_env(), capture_output=True, timeout=SECONDS, check=False, text=True
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout


def _windows(pids: list[int]) -> bool:
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: dict[int, int] = {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(window: int, _more: int) -> bool:
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if user32.IsWindowVisible(window) and user32.GetWindowTextLengthW(window):
            found.setdefault(owner.value, window)
        return True

    user32.EnumWindows(look, 0)
    for pid in pids:
        if pid in found:
            user32.ShowWindow(found[pid], 9)  # SW_RESTORE
            return bool(user32.SetForegroundWindow(found[pid]))
    return False
