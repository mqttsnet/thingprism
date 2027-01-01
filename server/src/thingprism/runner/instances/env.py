"""The environment an official tool is started with.

It is the user's own (from their login shell), minus what would point the tool at another sign-in
or change how it runs, plus the account's directory, proxy and time zone. Removing matters as much
as adding: one inherited API key and every account silently uses the same one.
"""

import fnmatch
from collections.abc import Iterable, Mapping

from thingprism.integrations.providers.base import Homes, Machine, Provider

ALWAYS_REMOVED = (
    "NODE_OPTIONS",  # would be injected into every Node program, the tools included
    "ELECTRON_*",
    "THINGPRISM_*",
    "PYTHONHOME",
    "PYTHONPATH",
    "_PYI_*",
    "VSCODE_*",
    "TERM_SESSION_ID",
)
PROXY_NAMES = ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "NO_PROXY")
THIS_COMPUTER = "localhost,127.0.0.1,::1"


def without(env: Mapping[str, str], patterns: Iterable[str]) -> dict[str, str]:
    wanted = tuple(patterns)
    return {k: v for k, v in env.items() if not any(fnmatch.fnmatchcase(k, p) for p in wanted)}


def compose(
    provider: Provider,
    homes: Homes,
    machine: Machine,
    *,
    proxy_url: str | None = None,
    timezone: str | None = None,
    locale: str | None = None,
    direct: str | None = None,
) -> dict[str, str]:
    """``proxy_url`` is the local relay, never the proxy itself: its password would show to every
    program of this user. Without one the user's own proxy settings stay as they are. ``direct``: a host
    that is reached without it."""
    isolation = provider.isolation
    env = without(machine.environ, (*ALWAYS_REMOVED, *(isolation.scrub if isolation else ())))
    if isolation is not None:
        env |= isolation.environment(homes, machine)
    if proxy_url:
        env = without(env, [n for name in PROXY_NAMES for n in (name, name.lower())])
        for name in ("HTTPS_PROXY", "HTTP_PROXY"):
            env[name] = env[name.lower()] = proxy_url
        # A tool's own server on this computer (sign-in, MCP) is reached directly.
        env["NO_PROXY"] = env["no_proxy"] = f"{THIS_COMPUTER},{direct}" if direct else THIS_COMPUTER
    elif direct and any(env.get(n) or env.get(n.lower()) for n in PROXY_NAMES[:3]):
        reached = env.get("NO_PROXY") or env.get("no_proxy")
        env["NO_PROXY"] = env["no_proxy"] = f"{reached},{direct}" if reached else direct
    if timezone:
        env["TZ"] = timezone
    if locale:
        env["LANG"] = env["LC_ALL"] = f"{locale.replace('-', '_')}.UTF-8"
    return env
