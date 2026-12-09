"""Outbound web access: reading public pages (``fetch``) and web search providers (``search``)."""

import socket
from dataclasses import dataclass, field

import httpx2

from .fetch import Resolver


@dataclass(frozen=True, slots=True)
class Outbound:
    """How the server reaches the outside. Tests replace the transport and the resolver."""

    transport: httpx2.BaseTransport | None = None
    resolver: Resolver = field(default=socket.getaddrinfo)
