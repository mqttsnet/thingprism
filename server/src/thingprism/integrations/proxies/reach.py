"""How long a proxy takes, and which hosts it can reach.

A TLS connection to the official host through the proxy, closed as soon as it stands: no request is
sent, nobody signs in and nothing is charged. Finishing TLS matters, because some proxies say
"connected" before they have tried.
"""

import asyncio
import ssl
import time
from collections.abc import Iterable
from dataclasses import dataclass

from . import background
from .endpoint import ProxyEndpoint, ProxyError
from .upstream import open_tunnel

TIMEOUT = 10.0


@dataclass(frozen=True, slots=True)
class Reach:
    latency_ms: int | None
    """Milliseconds until TLS stands, name lookup by the proxy included. ``None``: not reached."""
    error: ProxyError | None = None


def reach(
    endpoint: ProxyEndpoint,
    hosts: Iterable[str],
    *,
    timeout: float = TIMEOUT,
    tls: ssl.SSLContext | None = None,
) -> dict[str, Reach]:
    """Try every ``host`` or ``host:port`` at the same time. Never raises for a failed connection."""
    context = tls or ssl.create_default_context()
    names = list(dict.fromkeys(hosts))

    async def all_hosts() -> list[Reach]:
        return await asyncio.gather(*(_one(endpoint, name, timeout, context) for name in names))

    return dict(zip(names, background.run(all_hosts()), strict=True))


def latency(results: dict[str, Reach]) -> int | None:
    """The proxy's own latency: the quickest host, since the others add their own distance."""
    return min((r.latency_ms for r in results.values() if r.latency_ms is not None), default=None)


def fault(results: dict[str, Reach]) -> ProxyError | None:
    """Why the proxy is unusable, or ``None`` when at least one host was reached."""
    if latency(results) is not None:
        return None
    errors = [r.error for r in results.values() if r.error is not None]
    return next((e for e in errors if e.is_proxy_fault), errors[0] if errors else None)


async def _one(endpoint: ProxyEndpoint, name: str, seconds: float, context: ssl.SSLContext) -> Reach:
    host, _, port = name.partition(":")
    started = time.monotonic()
    try:
        _, writer = await open_tunnel(endpoint, host, int(port or 443), seconds=seconds)
    except ProxyError as exc:
        return Reach(None, exc)
    try:
        async with asyncio.timeout(seconds):
            await writer.start_tls(context, server_hostname=host)
        return Reach(max(1, round((time.monotonic() - started) * 1000)))
    except ssl.SSLCertVerificationError:
        return Reach(None, ProxyError("target_unreachable", "证书不对，代理可能改动了加密连接"))
    except OSError:  # timeouts and other TLS failures included
        return Reach(None, ProxyError("target_unreachable", "代理连上后没有回应"))
    finally:
        writer.transport.abort()
