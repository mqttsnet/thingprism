"""Where a request comes from, as far as that can be believed."""

import ipaddress
from pathlib import Path

from fastapi import Request

from thingprism.integrations.proxies import is_local

from .schemas import GatewayClientOrigin

_BY_WAY_OF = (
    "forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "x-real-ip", "via",
    "cf-connecting-ip", "true-client-ip", "x-client-ip",
)  # fmt: skip
HIDDEN = "behind-a-proxy"
"""No address: somebody is there, but the proxy in front does not say who."""


def came_from(request: Request) -> str | None:
    """The address of whoever asks.

    A reverse proxy on this machine makes everybody look like this machine. When it says who asks
    (``X-Forwarded-For``, sent from an address in ``THINGPRISM_FORWARDED_ALLOW_IPS``), the server has put
    that in place of the proxy's own address. When it does not, only the traces of a proxy tell: then
    nobody counts as being here, and only a gateway that is open to the internet answers.
    """
    ip = request.client.host if request.client else None
    if ip is None or not any(name in request.headers for name in _BY_WAY_OF):
        return ip
    named = [part.strip() for part in request.headers.get("x-forwarded-for", "").split(",")]
    resolved = any(ip in (part.strip("[]"), part.rpartition(":")[0].strip("[]")) for part in named)
    return ip if resolved and not _is_this_machine(ip) else HIDDEN


def docker_host() -> str | None:
    """Inside a container, connections from the computer itself come from the network's gateway."""
    if not Path("/.dockerenv").exists():
        return None
    try:
        for line in Path("/proc/net/route").read_text().splitlines()[1:]:
            fields = line.split()
            if fields[1] == "00000000":
                return str(ipaddress.ip_address(int.from_bytes(bytes.fromhex(fields[2])[::-1], "big")))
    except (OSError, ValueError, IndexError):
        pass
    return None


def classify_origin(client_ip: str | None) -> tuple[str | None, GatewayClientOrigin | None]:
    """Normalize a client address and classify it as ``local``, ``lan`` or ``remote``."""
    if not client_ip:
        return None, None
    if client_ip == "testclient":
        return None, "local"
    if client_ip == HIDDEN:
        return None, "remote"
    try:
        addr = ipaddress.ip_address(client_ip)
    except ValueError:
        return None, None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    text = str(addr)
    if addr.is_loopback or text == docker_host():
        return text, "local"
    if is_local(text):
        return text, "lan"
    return text, "remote"


def _is_this_machine(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_loopback
    except ValueError:
        return False
