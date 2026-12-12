"""Chromium profiles for account environments, driven with Playwright's sync API.

One ``Browser`` owns one Playwright instance and one persistent profile and must be used from the
thread that created it. Only what a person would set on their own browser is set: language, time
zone, window size and proxy. Nothing about the browser's identity is changed or hidden, and no
script is added to the pages.

What a page can reach stays behind the proxy and away from the runner's machine:

- WebRTC may not send UDP around the proxy (Chromium's ``webrtc.ip_handling_policy``, the setting
  Google's WebRTC Network Limiter extension makes), which would show the runner's own address to
  any site that asks a STUN server. Without a proxy the policy is left at Chromium's default.
- Through a proxy elsewhere, every request goes to the proxy, local addresses included (Playwright
  does not let loopback bypass it), so nothing on this machine or its network is reachable.
- Chromium speaks SOCKS5 only without a password; such a proxy goes through a local relay
  (``relay.SocksRelay``) that signs in for it and refuses local destinations.
- Without a proxy, and through a proxy on this machine or its network (a proxy client the member
  runs), Chromium's local network access checks keep pages from public sites from fetching or
  framing loopback and private addresses; the permission they would ask for is denied, as are
  location, notifications, camera and the like, since a headless browser has no one to ask. The
  checks decide by the address a page came from, and through a proxy that is the proxy's, so for a
  local proxy local addresses do not go through it (``LOCAL_BYPASS``) and its address is marked as
  the public internet it leads to. The checks do not cover a page navigating itself to a local
  address; see docs/architecture.md.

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
import socket
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from .relay import SocksRelay, is_local

if TYPE_CHECKING:
    from playwright.sync_api import BrowserContext, Page, Playwright

log = logging.getLogger("thingprism.browser")

CHANNEL = "chromium"
"""The full Chromium build in its new headless mode (``playwright install --no-shell chromium``)."""

SESSION_COOKIES = "thingprism-session-cookies.json"
"""Cookies without an expiry date, kept in the profile between launches."""

PROFILE_LOCK = "thingprism.lock"
CHROMIUM_LOCKS = ("SingletonLock", "SingletonCookie", "SingletonSocket")

LOCAL_BYPASS = (
    "localhost",
    "*.localhost",
    "0.0.0.0/8",
    "127.0.0.0/8",
    "10.0.0.0/8",
    "100.64.0.0/10",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "169.254.0.0/16",
    "[::1]",
    "fc00::/7",
    "fe80::/10",
)
"""For a proxy on this machine or its network: addresses that do not go through it, so Chromium's
local network checks see them. The same ranges as ``relay.LOCAL_NETWORKS``."""

WEBRTC_BEHIND_PROXY = "disable_non_proxied_udp"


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


def _set_webrtc_policy(profile_dir: Path, *, proxied: bool) -> None:
    """Write the WebRTC setting into the profile's preferences before Chromium reads them."""
    path = profile_dir / "Default" / "Preferences"
    try:
        prefs = json.loads(path.read_text()) if path.is_file() else {}
    except ValueError:
        prefs = {}  # Chromium would discard an unreadable file too
    if not isinstance(prefs, dict):
        prefs = {}
    webrtc = prefs.get("webrtc")
    webrtc = dict(webrtc) if isinstance(webrtc, dict) else {}
    if proxied:
        webrtc["ip_handling_policy"] = WEBRTC_BEHIND_PROXY
    else:
        webrtc.pop("ip_handling_policy", None)
    if webrtc == prefs.get("webrtc", {}):
        return
    prefs["webrtc"] = webrtc
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(".thingprism-tmp")
    tmp.write_text(json.dumps(prefs))
    tmp.replace(path)


def proxy_options(
    proxy: tuple[str, str | None, str | None] | None,
) -> tuple[dict[str, str] | None, list[str], SocksRelay | None]:
    """Playwright's proxy option, the Chromium switches that go with it, and the relay to close
    with the browser, if one was started."""
    if not proxy:
        return None, [], None
    server, username, password = proxy
    if username and server.startswith("socks5://"):
        parts = urlsplit(server)
        if not parts.hostname or not parts.port:
            raise ValueError(f"代理地址不完整：{server}")
        relay = SocksRelay(parts.hostname, parts.port, username, password or "")
        return {"server": relay.server}, [], relay
    options = {"server": server} | ({"username": username, "password": password or ""} if username else {})
    exits = _public_exits(server)
    if not exits:
        return options, [], None
    options["bypass"] = ",".join(LOCAL_BYPASS)
    return options, [f"--ip-address-space-overrides={','.join(exits)}"], None


def _public_exits(server: str) -> list[str]:
    """``ip:port=public`` for each address of a proxy on this machine or its local network."""
    parts = urlsplit(server)
    try:
        host, port = parts.hostname, parts.port
    except ValueError:
        return []
    if not host or not port:
        return []
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return []
    overrides: list[str] = []
    for *_, sockaddr in found:
        address = str(sockaddr[0])
        if is_local(address):
            endpoint = f"[{address}]:{port}=public" if ":" in address else f"{address}:{port}=public"
            if endpoint not in overrides:
                overrides.append(endpoint)
    return overrides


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
        self._relay: SocksRelay | None = None
        try:
            _set_webrtc_policy(spec.profile_dir, proxied=spec.proxy is not None)
            proxy, args, self._relay = proxy_options(spec.proxy)
            self._playwright: Playwright = sync_playwright().start()
        except BaseException:
            self._stop_relay()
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
            "args": args,
        }
        if proxy:
            options["proxy"] = proxy
        try:
            self.context: BrowserContext = self._playwright.chromium.launch_persistent_context(**options)
        except BaseException:
            self._playwright.stop()
            self._stop_relay()
            _release_profile(self._lock)
            raise
        self.context.on("dialog", lambda dialog: dialog.dismiss())
        # Never closed: with no page left, Chromium would end the session and drop session cookies.
        self._anchor = self.context.pages[0] if self.context.pages else self.context.new_page()
        self._restore_session()

    def _stop_relay(self) -> None:
        if self._relay is not None:
            self._relay.close()
            self._relay = None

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
        self._stop_relay()
        _release_profile(self._lock)
        self._lock = None


def remove_profile(profile_dir: Path) -> None:
    if profile_dir.is_dir():
        shutil.rmtree(profile_dir, ignore_errors=True)


def browsers_path() -> str | None:
    return os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
