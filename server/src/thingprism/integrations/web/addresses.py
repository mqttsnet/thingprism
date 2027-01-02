"""Which addresses this installation may reach when a user has typed them in. One rule for all of them:
model services, MCP servers, webhooks and proxies.

- **Never:** link-local addresses and those at which clouds hand their machines passwords. No service a
  user could mean is there.
- **The own network** (this machine, private and shared addresses): right on one's own computer, where
  Ollama or an MCP server runs next to ThingPrism. On a server that many share it would let an admin of
  one workspace look around in the operator's network, so an installation can switch it off
  (``THINGPRISM_ALLOW_PRIVATE_ADDRESSES``).
- **Everything else** is the internet.

A name is looked up once, every address it has must be allowed, and the connection goes to exactly
those: a second, different answer cannot change where it leads. TLS still checks the name. When a request
goes through a proxy, the rule is applied to the proxy; where that connects to is seen from its network.
"""

import asyncio
import ipaddress
import socket
from collections.abc import Callable, Iterable
from http.cookiejar import CookieJar, DefaultCookiePolicy
from typing import Any

import httpcore2
import httpx2

from thingprism.core.reasons import register_reasons

Resolver = Callable[..., list[tuple[Any, ...]]]
Address = ipaddress.IPv4Address | ipaddress.IPv6Address

register_reasons(
    {
        "address_never": ("这个地址不能使用", "This address cannot be used"),
        "address_private": (
            "这个地址在内网里，这台服务器不允许访问内网地址",
            "This address is in a local network, which this server may not reach",
        ),
        "address_unknown": (
            "找不到这个地址，请检查有没有写错",
            "This address does not exist, check its spelling",
        ),
    }
)


def _networks(*names: str) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    return tuple(ipaddress.ip_network(name) for name in names)


NEVER = _networks(
    "169.254.0.0/16", "fe80::/10",  # link-local; most clouds answer their machines at 169.254.169.254
    "100.100.100.200/32", "192.0.0.192/32", "fd00:ec2::/32",  # and these at others
    "0.0.0.0/8", "::/128", "224.0.0.0/4", "240.0.0.0/4", "ff00::/8",
)  # fmt: skip
OWN = _networks(
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "192.0.0.0/24",
    "::1/128", "fc00::/7", "fec0::/10",
)  # fmt: skip
"""198.18.0.0/15 is not among them: proxy programs hand out such addresses for every site (fake-ip)."""


class AddressRefused(httpx2.ConnectError):
    """Also an ordinary connection error, so that code which knows nothing of the rule says "cannot be
    reached". ``code`` is a registered reason."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class AddressRule:
    """``own_network``: whether this installation may reach its own network."""

    def __init__(self, *, own_network: bool = True, resolver: Resolver = socket.getaddrinfo) -> None:
        self.own_network = own_network
        self._resolver = resolver

    def addresses(self, host: str, port: int) -> list[str]:
        """Where a name leads, in the order in which to try. Blocks; raises ``AddressRefused``."""
        host = host.strip("[]")
        try:
            found = [str(ipaddress.ip_address(host.split("%")[0]))]
        except ValueError:
            try:
                infos = self._resolver(host, port, type=socket.SOCK_STREAM)
            except (OSError, UnicodeError):
                infos = []
            found = list(dict.fromkeys(str(info[4][0]).split("%")[0] for info in infos))
        if not found:
            raise AddressRefused("address_unknown")
        for value in found:
            self._check(ipaddress.ip_address(value))
        return found

    def is_own(self, host: str, port: int) -> bool:
        """Whether a name leads only into the own network. Blocks; raises ``AddressRefused``."""
        found = [ipaddress.ip_address(value) for value in self.addresses(host, port)]
        return all(any(meant in network for meant in _meant(a) for network in OWN) for a in found)

    def _check(self, address: Address) -> None:
        for meant in _meant(address):
            if any(meant in network for network in NEVER):
                raise AddressRefused("address_never")
            if not self.own_network and any(meant in network for network in OWN):
                raise AddressRefused("address_private")

    # -------------------------------------------------------------- clients that keep to it

    def client(self, **options: Any) -> httpx2.Client:
        """Like ``httpx2.Client``. This process's own proxy settings are ignored, and redirects are not
        followed: where they lead has not been typed in by anybody."""
        to_proxy = bool(options.get("proxy"))
        transport = httpx2.HTTPTransport(**_for_transport(options))
        _use(transport, _Backend(self, to_proxy=to_proxy))
        return httpx2.Client(transport=transport, trust_env=False, follow_redirects=False, **options)

    def async_client(self, **options: Any) -> httpx2.AsyncClient:
        to_proxy = bool(options.get("proxy"))
        transport = httpx2.AsyncHTTPTransport(**_for_transport(options))
        _use(transport, _AsyncBackend(self, to_proxy=to_proxy))
        return httpx2.AsyncClient(transport=transport, trust_env=False, follow_redirects=False, **options)


def no_cookies() -> CookieJar:
    """For a client that several accounts share: it takes no cookie, so it has none to send."""
    return CookieJar(DefaultCookiePolicy(allowed_domains=[]))


def _meant(address: Address) -> Iterable[Address]:
    """The address, and the IPv4 address that some kinds of IPv6 address only wrap."""
    yield address
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            yield address.ipv4_mapped
        if address.sixtofour is not None:
            yield address.sixtofour
        if address in _NAT64:
            yield ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)


_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def _for_transport(options: dict[str, Any]) -> dict[str, Any]:
    """What httpx itself would give to the transport it makes."""
    taken = {
        name: options.pop(name)
        for name in ("verify", "cert", "http1", "http2", "limits", "proxy")
        if name in options
    }
    return {"trust_env": False, **taken}


def _use(transport: httpx2.HTTPTransport | httpx2.AsyncHTTPTransport, backend: object) -> None:
    """The library opens every connection through this object, also the one to a proxy, but its transports
    have no option for it. ``test_addresses`` notices when a new version keeps it elsewhere."""
    if not hasattr(transport._pool, "_network_backend"):
        raise RuntimeError("httpx2 keeps its network backend elsewhere now")
    transport._pool._network_backend = backend  # type: ignore[assignment]


def _failed(failure: Exception | None, *, to_proxy: bool) -> Exception:
    """A client with a proxy connects to nothing but the proxy, so then it is the proxy that is not there.
    The library itself says so only when the proxy has answered."""
    assert failure is not None  # noqa: S101 - there is at least one address
    return httpcore2.ProxyError(str(failure)) if to_proxy else failure


class _Backend(httpcore2.NetworkBackend):
    def __init__(self, rule: AddressRule, *, to_proxy: bool) -> None:
        self._rule = rule
        self._to_proxy = to_proxy
        self._inner: Any = httpcore2.SyncBackend()

    def connect_tcp(self, host: str, port: int, *args: Any, **options: Any) -> httpcore2.NetworkStream:
        failure: Exception | None = None
        for address in self._rule.addresses(host, port):
            try:
                return self._inner.connect_tcp(address, port, *args, **options)
            except (httpcore2.ConnectError, httpcore2.ConnectTimeout) as exc:
                failure = failure or exc
        raise _failed(failure, to_proxy=self._to_proxy)

    def sleep(self, seconds: float) -> None:
        self._inner.sleep(seconds)


class _AsyncBackend(httpcore2.AsyncNetworkBackend):
    def __init__(self, rule: AddressRule, *, to_proxy: bool) -> None:
        self._rule = rule
        self._to_proxy = to_proxy
        self._inner: Any = httpcore2.AnyIOBackend()

    async def connect_tcp(
        self, host: str, port: int, *args: Any, **options: Any
    ) -> httpcore2.AsyncNetworkStream:
        failure: Exception | None = None
        for address in await asyncio.to_thread(self._rule.addresses, host, port):
            try:
                return await self._inner.connect_tcp(address, port, *args, **options)
            except (httpcore2.ConnectError, httpcore2.ConnectTimeout) as exc:
                failure = failure or exc
        raise _failed(failure, to_proxy=self._to_proxy)

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)
