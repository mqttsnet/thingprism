"""Proxies: signing in to them for the tools, and finding out whether and where they work.

- ``relay``: a local HTTP proxy in front of the real one, for tools, web views and browsers;
  ``relay_process`` runs one next to a tool that outlives ThingPrism.
- ``upstream``: the only code that connects, and only to the proxy itself.
- ``reach``, ``exit``: latency, which vendors it reaches, and where it comes out.
- ``paste``, ``local``: proxies that a user pasted, and those that run on this computer.
- ``countries``: language and time zone of the place it comes out.
- ``device``: the checks as a command for a user's computer.

Rules that hold everywhere here: a proxy that fails never becomes a direct connection, names are
resolved by the proxy, and passwords appear in no text, log or process argument.
"""

from .endpoint import KINDS, ProxyEndpoint, ProxyError, ProxyKind
from .local_networks import is_local
from .relay import Relay

__all__ = ["KINDS", "ProxyEndpoint", "ProxyError", "ProxyKind", "Relay", "is_local"]
