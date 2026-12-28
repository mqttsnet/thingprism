"""Chrome and Edge for one account: command line, environment and preferences.

Everything is a switch or a setting the browser offers its own users. Tried with Chrome 159 on macOS:

- ``--webrtc-ip-handling-policy`` keeps WebRTC behind the proxy. The older name of the switch
  (``--force-…``) is accepted and does nothing, so the preference is written as well and the check of an
  environment looks at the result.
- The time zone comes from ``TZ``, the languages a page is asked in from ``--accept-lang``. The one that
  dates and numbers are written in follows the browser's own language, which macOS takes from
  ``-AppleLanguages`` (its documented setting for one process) and Linux from ``LANGUAGE``.
- ``--app`` opens one page in a window of its own. The browser then ignores everything else that is not a
  switch, such as the value of ``-AppleLanguages``.
- No control channel: a browser that has one tells every page that it is automated.
"""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .engines import System
from .settings import EnvironmentSettings

DENY, ASK = 2, 3
LOCAL_NETWORK = ("local_network_access", "local_network", "loopback_network")
"""One permission in older versions, two in newer ones. An unknown name does no harm."""
ONLY_PROXIED = "disable_non_proxied_udp"


def data_argument(profile: Path) -> str:
    """What our browser is found again by: no other program has this directory."""
    return f"--user-data-dir={profile}"


def arguments(
    url: str,
    profile: Path,
    system: System,
    settings: EnvironmentSettings,
    *,
    locale: str | None,
    relay: str | None,
    reach: Sequence[str] = (),
) -> list[str]:
    """``relay``: the way out without credentials. ``reach``: ``host:port`` on this computer the page has
    to get to, which is where the official program waits for the end of its sign-in.

    A browser that is running already takes the page over and ignores the rest. It is given everything all
    the same: should it end at that very moment, the new one takes its place, and must not go out without
    the proxy."""
    found = [
        data_argument(profile),
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-sync",
    ]
    if relay is not None:
        # Without <-loopback> the browser would go to this computer directly, past the relay's refusal.
        found += [f"--proxy-server={relay}", f"--proxy-bypass-list={';'.join(['<-loopback>', *reach])}"]
    if settings.webrtc_proxy_only:
        found.append(f"--webrtc-ip-handling-policy={ONLY_PROXIED}")
    if locale is not None:
        found += [f"--lang={locale}", f"--accept-lang={locale}"]
    if settings.window.mode == "fixed":
        found.append(f"--window-size={settings.window.width},{settings.window.height}")
    found.append(f"--app={url}")
    if locale is not None and system == "macos":
        found += ["-AppleLanguages", f"({locale})"]
    return found


def environment(system: System, timezone: str | None, locale: str | None) -> dict[str, str]:
    """The variables that differ from the user's own."""
    added: dict[str, str] = {}
    if timezone is not None and system != "windows":
        added["TZ"] = timezone
    if locale is not None and system == "linux":
        added["LANGUAGE"] = locale.replace("-", "_")
    return added


def preferences(current: Mapping[str, Any], settings: EnvironmentSettings) -> dict[str, Any]:
    """The profile's preferences with ours in place. Everything else in them stays."""
    prefs = dict(current)
    webrtc = _part(prefs, "webrtc")
    if settings.webrtc_proxy_only:
        webrtc["ip_handling_policy"] = ONLY_PROXIED
    else:
        webrtc.pop("ip_handling_policy", None)
    profile = _part(prefs, "profile")
    asked = _part(profile, "default_content_setting_values")
    asked["geolocation"] = DENY if settings.geolocation == "deny" else ASK
    for name in LOCAL_NETWORK:
        if settings.block_local:
            asked[name] = DENY
        else:
            asked.pop(name, None)
    # The account signs in to the site. Signing the browser itself in would send its data to Google.
    _part(prefs, "signin")["allowed_on_next_startup"] = False
    return prefs


def _part(whole: dict[str, Any], name: str) -> dict[str, Any]:
    """The named part as a copy inside ``whole``, so that what was read is not changed."""
    found = whole.get(name)
    whole[name] = part = dict(found) if isinstance(found, dict) else {}
    return part
