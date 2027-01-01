"""Outbound web access: which addresses may be reached (``addresses``), the releases API (``releases``) and
the newest versions of packages (``packages``)."""

from dataclasses import dataclass, field

import httpx2

from .addresses import AddressRefused, AddressRule, no_cookies


@dataclass(frozen=True, slots=True)
class Outbound:
    """How the server reaches the outside. Tests replace the transport."""

    transport: httpx2.BaseTransport | None = None
    addresses: AddressRule = field(default_factory=AddressRule)
    """Which addresses may be reached that a user has typed in."""


__all__ = ["AddressRefused", "AddressRule", "Outbound", "no_cookies"]
