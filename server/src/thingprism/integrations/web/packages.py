"""The newest version of a package, asked of the npm registry: where ``npm install -g`` gets it from.

The request names the package and nothing else: not who asks, nor what is installed. The User-Agent
is the version of ThingPrism.
"""

import json
from urllib.parse import quote

import httpx2

TIMEOUT = httpx2.Timeout(10.0)
MAX_ANSWER = 512 * 1024
"""Some packages have a tag for every build: some twenty kilobytes."""
LONGEST = 80


class NotAsked(Exception):
    """The registry could not be asked, or its answer is none. ``reached``: it is there, and only this package
    did not work."""

    def __init__(self, why: str, *, reached: bool) -> None:
        super().__init__(why)
        self.reached = reached


def newest_version(
    registry: str, package: str, *, user_agent: str, transport: httpx2.BaseTransport | None = None
) -> str:
    """What ``npm install -g <package>@latest`` would install now. Raises ``NotAsked``."""
    url = f"{registry.rstrip('/')}/-/package/{quote(package, safe='@')}/dist-tags"
    headers = {"Accept": "application/json", "User-Agent": user_agent}
    try:
        with (
            httpx2.Client(timeout=TIMEOUT, transport=transport) as client,
            client.stream("GET", url, headers=headers) as response,
        ):
            if response.status_code != 200:
                raise NotAsked(f"{package}: HTTP {response.status_code}", reached=response.status_code != 429)
            answer = b""
            for chunk in response.iter_bytes():
                answer += chunk
                if len(answer) > MAX_ANSWER:
                    raise NotAsked(f"{package}: the answer is too long", reached=True)
    except httpx2.TransportError as exc:
        raise NotAsked(f"{package}: {type(exc).__name__}", reached=False) from None
    try:
        version = json.loads(answer)["latest"]
    except (ValueError, KeyError, TypeError):
        raise NotAsked(f"{package}: the answer names no version", reached=True) from None
    if not isinstance(version, str) or not version or len(version) > LONGEST:
        raise NotAsked(f"{package}: the answer names no version", reached=True)
    return version
