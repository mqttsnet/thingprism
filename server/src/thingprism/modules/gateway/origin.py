"""Where a request comes from, as far as that can be believed."""

import ipaddress

from fastapi import Request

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


def _is_this_machine(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_loopback
    except ValueError:
        return False
