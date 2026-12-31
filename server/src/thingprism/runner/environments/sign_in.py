"""Where the page of an official sign-in opens.

The official program does the sign-in in every case and prints the address of its page. That page opens
either in the account's own environment, which goes out through the account's proxy, or in a browser the
user names, with that browser's network and whoever is signed in there. The second only when the user
chose it: the first never falls back to it.
"""

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from thingprism.core.schemas import Reason
from thingprism.integrations.providers.base import Machine, SignInProgress, SignInRun, SignInState, ToolFailed

from ..instances import opening
from . import browsers
from .reasons import reason
from .spec import PageSpec
from .windows import Environments, StartApp

CLOSED_GRACE_SECONDS = 5.0
"""The program may still be at it when the user closes the window after the last step."""

BrowserName = Literal["default", "chrome", "safari", "edge", "firefox", "brave", "arc", "chromium"]
_MACOS: dict[str, str] = {
    "chrome": "Google Chrome",
    "safari": "Safari",
    "edge": "Microsoft Edge",
    "firefox": "Firefox",
    "brave": "Brave Browser",
    "arc": "Arc",
    "chromium": "Chromium",
}
_LINUX: dict[str, tuple[str, ...]] = {
    "chrome": ("google-chrome", "google-chrome-stable"),
    "edge": ("microsoft-edge", "microsoft-edge-stable"),
    "firefox": ("firefox",),
    "brave": ("brave-browser", "brave"),
    "chromium": ("chromium", "chromium-browser"),
}
_WINDOWS: dict[str, str] = {
    "chrome": "chrome.exe",
    "edge": "msedge.exe",
    "firefox": "firefox.exe",
    "brave": "brave.exe",
    "arc": "Arc.exe",
    "chromium": "chrome.exe",
}
_SAFARI_IS_IN = Path("/System/Cryptexes/App/System/Applications")
_NAMES: dict[str, str] = {
    "chrome": "Chrome",
    "safari": "Safari",
    "edge": "Edge",
    "firefox": "Firefox",
    "brave": "Brave",
    "arc": "Arc",
    "chromium": "Chromium",
}


class SignInPlace(BaseModel):
    """What the server says about it, together with the sign-in."""

    page: PageSpec | None = None
    """The environment to open the page in; its address comes from the official program."""
    browser: BrowserName = "default"
    """Without ``page``: which of the user's own browsers."""


class OwnWindow:
    """The page of one sign-in in the account's environment. It closes when the sign-in is over; when the
    user closes it first, the sign-in ends."""

    def __init__(self, environments: Environments, page: PageSpec) -> None:
        self._environments = environments
        self._page = page
        self._run: SignInRun | None = None
        self._over = threading.Event()
        self._opened_here = False
        self.problem: Reason | None = None

    def watch(self, run: SignInRun) -> None:
        """The sign-in this window belongs to."""
        self._run = run

    def show(self, url: str) -> None:
        """Returns at once: the official program goes on waiting for the page meanwhile."""
        threading.Thread(target=self._show, args=(url,), name="sign-in-window", daemon=True).start()

    def _show(self, url: str) -> None:
        there = self._environments.is_open(self._page.identity_id)
        try:
            window = self._environments.open(self._page.model_copy(update={"url": url}))
        except ToolFailed as exc:
            return self._give_up(exc.reason)
        self._opened_here = not there or window.reach != ()
        if self._over.is_set():
            return self.close()
        while not window.wait(0.5):
            if self._over.is_set():
                return
        if not self._over.wait(CLOSED_GRACE_SECONDS):
            self._give_up(window.why or reason("sign_in_window_closed"))

    def _give_up(self, why: Reason) -> None:
        self.problem = why
        if self._run is not None:
            self._run.cancel()

    def end(self) -> None:
        """The sign-in is over, however it ended."""
        self._over.set()
        self.close()

    def told(self, done: SignInProgress) -> SignInProgress:
        """Its end in the user's terms: when the window was the reason, nobody pressed cancel."""
        if done.state is SignInState.CANCELLED and self.problem is not None:
            return SignInProgress(state=SignInState.FAILED, reason=self.problem)
        return done

    def close(self) -> None:
        if self._opened_here:
            self._environments.close(self._page.identity_id)


def open_in_browser(
    name: BrowserName,
    url: str,
    machine: Machine,
    default: Callable[[str], object],
    start: StartApp | None = None,
) -> None:
    """In the user's own browser. Raises ``ToolFailed`` when the named one is not there: another one would
    have other people signed in."""
    if name == "default":
        default(url)
        return
    start = start or opening.start_app
    command: list[str] | None = None
    if machine.system == "macos":
        app = _MACOS[name]
        if any((folder / f"{app}.app").exists() for folder in (*machine.app_dirs, _SAFARI_IS_IN)):
            command = ["/usr/bin/open", "-a", app, url]
    elif machine.system == "linux":
        found = (machine.find_command(each) for each in _LINUX.get(name, ()))
        program = next((p for p in found if p is not None), None)
        command = [str(program), url] if program else None
    else:
        program = browsers.installed(machine, _WINDOWS.get(name, ""))
        command = [str(program), url] if program else None
    if command is None:
        raise ToolFailed(reason("browser_named_missing", browser=_NAMES[name]))
    start(command, None, machine.home)
