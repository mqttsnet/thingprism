"""Chromium profiles for account environments, driven with Playwright's sync API.

One ``Browser`` owns one Playwright instance and one persistent profile and must be used from the
thread that created it. Only what a person would set on their own browser is set: language, time
zone, window size and proxy. Nothing about the browser's identity is changed or hidden.

Logins survive like they do in a desktop browser set to continue where it left off. Chromium ends
the browsing session, and forgets cookies without an expiry date, when its last page closes or the
browser exits; many sites keep a login in such a cookie. So a blank page stays open while the
browser runs, and those cookies are saved in the profile and put back on the next launch.

A profile is used by one browser at a time. Chromium guards this with lock files that name the
host, and every recreated container has a new host name, so after a rebuild Chromium would refuse
every profile. This module holds its own lock on the profile while the browser runs; the operating
system releases it however the process ends, so holding it proves Chromium's files are left over.
"""

import contextlib
import json
import logging
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from playwright.sync_api import BrowserContext, Page, Playwright

log = logging.getLogger("thingprism.browser")

CHANNEL = "chromium"
"""The full Chromium build in its new headless mode (``playwright install --no-shell chromium``)."""

SESSION_COOKIES = "thingprism-session-cookies.json"
"""Cookies without an expiry date, kept in the profile between launches."""

PROFILE_LOCK = "thingprism.lock"
CHROMIUM_LOCKS = ("SingletonLock", "SingletonCookie", "SingletonSocket")


class ProfileInUse(RuntimeError):
    def __init__(self) -> None:
        super().__init__("这个账号的浏览器正被另一个 ThingPrism 进程使用，同一个数据目录不能同时运行两个服务")


def _claim_profile(profile_dir: Path) -> int | None:
    """Lock the profile for this browser and clear Chromium's locks left by a stopped process.

    Returns the descriptor that holds the lock (None on Windows, where Chromium's lock is released
    with the process and is never left over).
    """
    if sys.platform == "win32":
        return None
    import fcntl

    fd = os.open(profile_dir / PROFILE_LOCK, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise ProfileInUse() from None
    for name in CHROMIUM_LOCKS:
        with contextlib.suppress(FileNotFoundError):
            (profile_dir / name).unlink()
    return fd


def _release_profile(fd: int | None) -> None:
    if fd is not None:
        os.close(fd)  # closing the descriptor releases the lock


@dataclass(frozen=True, slots=True)
class BrowserSpec:
    profile_dir: Path
    locale: str
    timezone: str
    width: int
    height: int
    proxy: tuple[str, str | None, str | None] | None = None
    """``(server, username, password)``."""


def available() -> str | None:
    """Name and build of the installed browser, or None when Playwright or Chromium is missing."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    try:
        with sync_playwright() as p:
            path = Path(p.chromium.executable_path)
            if not path.exists():
                return None
            build = next((part for part in path.parts if part.startswith("chromium")), "chromium")
            return f"Chromium ({build})"
    except Exception:
        log.exception("Playwright is installed but its browser cannot be found")
        return None


class Browser:
    def __init__(self, spec: BrowserSpec) -> None:
        from playwright.sync_api import sync_playwright

        self.spec = spec
        spec.profile_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._lock = _claim_profile(spec.profile_dir)
        try:
            self._playwright: Playwright = sync_playwright().start()
        except BaseException:
            _release_profile(self._lock)
            raise
        options: dict[str, Any] = {
            "user_data_dir": str(spec.profile_dir),
            "headless": True,
            "channel": CHANNEL,
            "locale": spec.locale,
            "timezone_id": spec.timezone,
            "viewport": {"width": spec.width, "height": spec.height},
            "accept_downloads": False,
        }
        if spec.proxy:
            server, username, password = spec.proxy
            options["proxy"] = {"server": server} | (
                {"username": username, "password": password or ""} if username else {}
            )
        try:
            self.context: BrowserContext = self._playwright.chromium.launch_persistent_context(**options)
        except BaseException:
            self._playwright.stop()
            _release_profile(self._lock)
            raise
        self.context.on("dialog", lambda dialog: dialog.dismiss())
        # Never closed: with no page left, Chromium would end the session and drop session cookies.
        self._anchor = self.context.pages[0] if self.context.pages else self.context.new_page()
        self._restore_session()

    def new_page(self) -> "Page":
        return self.context.new_page()

    def pages(self) -> list["Page"]:
        """Open pages, without the blank one that keeps the session alive."""
        return [p for p in self.context.pages if p is not self._anchor]

    def save_session(self) -> None:
        """Write the session cookies to the profile, so a relaunch or a crash keeps the login."""
        path = self.spec.profile_dir / SESSION_COOKIES
        try:
            cookies = [c for c in self.context.cookies() if c.get("expires", -1) < 0]
            tmp = path.with_suffix(".tmp")
            tmp.touch(mode=0o600)
            tmp.write_text(json.dumps(cookies))
            tmp.replace(path)
        except Exception:
            log.warning("saving the session cookies of %s failed", self.spec.profile_dir.name, exc_info=True)

    def _restore_session(self) -> None:
        path = self.spec.profile_dir / SESSION_COOKIES
        if not path.is_file():
            return
        try:
            cookies = json.loads(path.read_text())
            if cookies:
                self.context.add_cookies(cookies)
        except Exception:
            log.warning(
                "restoring the session cookies of %s failed", self.spec.profile_dir.name, exc_info=True
            )

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self.save_session()
        try:
            self.context.close()
        except Exception:
            log.debug("closing the context failed", exc_info=True)
        try:
            self._playwright.stop()
        except Exception:
            log.debug("stopping Playwright failed", exc_info=True)
        _release_profile(self._lock)
        self._lock = None


def remove_profile(profile_dir: Path) -> None:
    if profile_dir.is_dir():
        shutil.rmtree(profile_dir, ignore_errors=True)


def browsers_path() -> str | None:
    return os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
