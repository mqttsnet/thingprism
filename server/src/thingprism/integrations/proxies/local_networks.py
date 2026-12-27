"""Which destinations are this machine or its local network."""

import ipaddress

LOCAL_NETWORKS = tuple(
    ipaddress.ip_network(n)
    for n in (
        "0.0.0.0/8",
        "127.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "169.254.0.0/16",
        "::/128",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
)
"""This machine and local networks: loopback, private, shared (carrier NAT) and link-local
addresses. They are the ranges Chromium keeps public pages away from. 198.18.0.0/15 is not one of
them: proxy programs hand out such addresses for every site (fake-ip)."""


def is_local(host: str) -> bool:
    """Whether ``host``, a name or an address, is this machine or its local network.

    Only ``localhost`` names and literal addresses are recognised; other names are not resolved.
    """
    name = host.strip("[]").rstrip(".").lower()
    if name == "localhost" or name.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return any(address in network for network in LOCAL_NETWORKS)
