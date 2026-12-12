"""Official publishing APIs of platforms outside mainland China: OAuth, posting and, where
connected, reading a post's metrics (views, likes, comments, shares, saves).

``connector(platform, transport=…, base=…)`` returns the platform's connector. ``base`` points every
host of the platform at one stand-in (tests and ``tools/mock-platforms``); never set it otherwise.
"""

from collections.abc import Callable

import httpx2

from .base import (
    METRICS,
    App,
    AuthExpired,
    Connector,
    Counts,
    Credential,
    Failed,
    Grant,
    Http,
    Media,
    NotConnected,
    NotReady,
    OfficialError,
    Post,
    Receipt,
    Rejected,
    Target,
    Tokens,
    Unavailable,
    Unknown,
    pkce_pair,
)
from .bluesky import Bluesky
from .linkedin import LinkedIn
from .meta import Facebook, Instagram, Threads
from .pinterest import Pinterest
from .tiktok import TikTok
from .x import X, weighted_length
from .youtube import YouTube

CONNECTORS: dict[str, type[Connector]] = {
    c.id: c for c in (Instagram, Facebook, Threads, X, LinkedIn, TikTok, YouTube, Pinterest, Bluesky)
}


def connector(
    platform: str,
    *,
    transport: httpx2.BaseTransport | None = None,
    base: str | None = None,
    sleep: Callable[[float], None] | None = None,
) -> Connector:
    cls = CONNECTORS[platform]
    http = Http(cls.name, cls.hosts, base=base, transport=transport)
    if sleep is not None:
        http.sleep = sleep
    return cls(http)


__all__ = [
    "CONNECTORS",
    "METRICS",
    "App",
    "AuthExpired",
    "Connector",
    "Counts",
    "Credential",
    "Failed",
    "Grant",
    "Media",
    "NotConnected",
    "NotReady",
    "OfficialError",
    "Post",
    "Receipt",
    "Rejected",
    "Target",
    "Tokens",
    "Unavailable",
    "Unknown",
    "connector",
    "pkce_pair",
    "weighted_length",
]
