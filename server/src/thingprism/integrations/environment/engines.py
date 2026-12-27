"""What each way to show a page can do. Only what was tried or is documented is claimed.

``embedded``: a view inside the desktop app. ``browser``: a process of the installed Chrome or Edge with
a profile of its own. Tried on macOS 27 with Chrome 159: time zone and all three places a language
shows in follow the account. macOS gives an embedded view neither. Chrome on Windows takes the time zone
from the system and from nowhere else.
"""

from collections.abc import Collection
from typing import Literal

from pydantic import BaseModel

Engine = Literal["embedded", "browser"]
System = Literal["macos", "windows", "linux"]


class Applies(BaseModel):
    """Which settings reach the page. For the others the computer's own count, and the interface says so."""

    timezone: bool = False
    locale: bool = False
    webrtc: bool = False
    geolocation: bool = False
    local: bool = False
    window: bool = False
    signed_in: bool = False
    """Whether we see that somebody has signed in. A browser does not tell without being controlled, and
    a controlled one says so to every page; there the user confirms it."""


def applies(engine: Engine, system: System) -> Applies:
    if engine == "embedded":
        # Measured on macOS 27 and Debian 12: a view behind a proxy has no WebRTC at all, since it would
        # send past the proxy, and no view reaches this computer or its network. Not measured on Windows.
        # Location is always refused there, so "ask" does not reach the page.
        tight = system in ("macos", "linux")
        return Applies(locale=system == "windows", webrtc=tight, local=tight, window=True, signed_in=True)
    return Applies(
        timezone=system != "windows", locale=True, webrtc=True, geolocation=True, local=True, window=True
    )


def measured_tight(engine: Engine, system: System) -> bool:
    """Whether nothing goes past the proxy there: WebRTC and this computer's network, counted and not
    assumed. An engine for which that is not known opens no account with a proxy, whoever asks for it."""
    can = applies(engine, system)
    return can.webrtc and can.local


def choose(
    wanted: Literal["auto", "embedded", "browser"],
    system: System,
    possible: frozenset[Engine],
    *,
    needs: Collection[str] = (),
) -> Engine | None:
    """The engine for a page; ``None``: none of the possible ones will do. ``needs``: fields of ``Applies``
    this account relies on. The engine that misses the fewest is taken, the one inside the app first."""
    if wanted != "auto":
        return wanted if wanted in possible else None
    order: tuple[Engine, ...] = ("embedded", "browser")
    able: list[Engine] = [e for e in order if e in possible]
    able.sort(key=lambda e: sum(not getattr(applies(e, system), need) for need in needs))
    return able[0] if able else None
