"""A proxy as the rest of the program passes it around, and the ways connecting through it can fail."""

import base64
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import quote

from thingprism.integrations.web.addresses import AddressRule

ProxyKind = Literal["http", "https", "socks5"]
KINDS: tuple[ProxyKind, ...] = ("http", "https", "socks5")


@dataclass(frozen=True, slots=True)
class ProxyEndpoint:
    """Where a proxy is and how to sign in to it.

    The password is left out of ``repr`` so that a log line or a traceback with an endpoint in it
    does not reveal it. Only ``url`` and ``basic_auth`` contain it.
    """

    kind: ProxyKind
    host: str
    port: int
    username: str | None = None
    password: str | None = field(default=None, repr=False)
    addresses: AddressRule = field(default_factory=AddressRule, repr=False, compare=False)
    """What may be reached from here. A server that many share keeps to its own rule; on a user's
    computer a proxy program next to ThingPrism is the usual case."""

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown proxy type: {self.kind}")
        if not self.host or not 0 < self.port < 65536:
            raise ValueError("a proxy needs a host and a port between 1 and 65535")

    @property
    def address(self) -> str:
        """``scheme://host:port``, safe to show and to log."""
        return f"{self.kind}://{bracketed(self.host)}:{self.port}"

    @property
    def url(self) -> str:
        """The address with the credentials. Never log it or put it into an error."""
        if not self.username:
            return self.address
        auth = f"{quote(self.username, safe='')}:{quote(self.password or '', safe='')}"
        return f"{self.kind}://{auth}@{bracketed(self.host)}:{self.port}"

    @property
    def basic_auth(self) -> str | None:
        """The value of ``Proxy-Authorization`` for HTTP and HTTPS proxies."""
        if not self.username:
            return None
        return basic(self.username, self.password or "")


def basic(username: str, password: str) -> str:
    return "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()


def bracketed(host: str) -> str:
    """IPv6 addresses go in brackets wherever a port follows them."""
    return f"[{host}]" if ":" in host and not host.startswith("[") else host


ProxyErrorCode = Literal[
    "proxy_unreachable",  # nothing answers at the proxy's address
    "proxy_timeout",
    "proxy_auth",  # the proxy wants a username and password, or refused them
    "proxy_protocol",  # something answers, but not as a proxy of this type
    "proxy_not_allowed",  # its address is one that may not be reached from here
    "proxy_tls",  # the certificate of an HTTPS proxy
    "target_unreachable",  # the proxy works, but cannot reach the destination
    "target_refused",  # the destination is not allowed
    "proxy_held",  # it works, but may not be used now: its exit moved to another country
]


class ProxyError(Exception):
    """Connecting through a proxy failed. ``text`` is Chinese and safe to show: it names neither the
    proxy's address nor its credentials."""

    def __init__(self, code: ProxyErrorCode, text: str) -> None:
        super().__init__(text)
        self.code: ProxyErrorCode = code
        self.text = text

    @property
    def is_proxy_fault(self) -> bool:
        """Whether the proxy itself is to blame, not the destination."""
        return self.code not in ("target_unreachable", "target_refused", "proxy_held")
