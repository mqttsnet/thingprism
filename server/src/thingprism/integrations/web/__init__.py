"""Outbound web access: reading public pages (``fetch``) and the releases API (``releases``)."""

import socket
from dataclasses import dataclass, field

import httpx2

from .addresses import AddressRefused, AddressRule
from .fetch import Resolver


@dataclass(frozen=True, slots=True)
class Outbound:
    """How the server reaches the outside. Tests replace the transport and the resolver."""

    transport: httpx2.BaseTransport | None = None
    resolver: Resolver = field(default=socket.getaddrinfo)
    addresses: AddressRule = field(default_factory=AddressRule)
    """Which addresses may be reached that a user has typed in."""


__all__ = ["AddressRefused", "AddressRule", "Outbound"]
