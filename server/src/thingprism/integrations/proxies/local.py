"""Proxies that already run on this computer: Clash, v2rayN, Surge and the like.

Two hints, the system's proxy settings and the ports these programs use, and one test that decides:
does it answer as a proxy? The test talks to loopback only and sends nothing to the internet.
"""

import socket
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from urllib.parse import urlsplit
from urllib.request import getproxies

from .endpoint import ProxyKind

PORTS: dict[int, str] = {
    7890: "Clash",
    7891: "Clash",
    7897: "Clash Verge",
    10808: "v2rayN",
    10809: "v2rayN",
    1080: "",
    1086: "ShadowsocksX-NG",
    1087: "ShadowsocksX-NG",
    2080: "NekoBox",
    6152: "Surge",
    6153: "Surge",
    8118: "Privoxy",
    20170: "v2rayA",
    20171: "v2rayA",
}
"""Usual ports and the program behind them. The name is a guess that the user sees as such."""

PROBE_SECONDS = 0.5


@dataclass(frozen=True, slots=True)
class LocalProxy:
    kind: ProxyKind
    host: str
    port: int
    program: str
    """The program that usually listens there; empty when unknown."""
    is_system: bool
    """Whether the computer's own proxy setting points to it."""


def find_local(
    ports: Iterable[int] | None = None, *, system: dict[str, str] | None = None
) -> list[LocalProxy]:
    """Running proxies on 127.0.0.1, the system's own first. ``system`` replaces the settings of this
    computer (``{"http": "http://127.0.0.1:7890"}``) in tests."""
    ours = _system_ports(getproxies() if system is None else system)
    candidates = list(dict.fromkeys([*ours, *(PORTS if ports is None else ports)]))
    with ThreadPoolExecutor(max_workers=8, thread_name_prefix="local-proxy") as pool:
        kinds = pool.map(probe, candidates)
    return [
        LocalProxy(kind, "127.0.0.1", port, PORTS.get(port, ""), port in ours)
        for port, kind in zip(candidates, kinds, strict=True)
        if kind is not None
    ]


def probe(port: int, seconds: float = PROBE_SECONDS) -> ProxyKind | None:
    """What kind of proxy listens on a loopback port; HTTP when it speaks both."""
    if _speaks_http(port, seconds):
        return "http"
    return "socks5" if _speaks_socks(port, seconds) else None


def _speaks_http(port: int, seconds: float) -> bool:
    # Asking for a tunnel to its own port needs no other machine. A web server answers 4xx.
    target = f"127.0.0.1:{port}"
    answer = _ask(port, f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode(), 12, seconds)
    return answer.startswith(b"HTTP/1.") and answer[9:12] in (b"200", b"407")


def _speaks_socks(port: int, seconds: float) -> bool:
    answer = _ask(port, b"\x05\x02\x00\x02", 2, seconds)
    return len(answer) == 2 and answer[0] == 5 and answer[1] in (0, 2, 255)


def _ask(port: int, question: bytes, size: int, seconds: float) -> bytes:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=seconds) as sock:
            sock.sendall(question)
            answer = b""
            while len(answer) < size and (chunk := sock.recv(size - len(answer))):
                answer += chunk
            return answer
    except OSError:
        return b""


def _system_ports(settings: dict[str, str]) -> list[int]:
    ports = []
    for name in ("https", "http", "all", "socks"):
        try:
            parts = urlsplit(settings.get(name, ""))
            if parts.hostname in ("127.0.0.1", "localhost", "::1") and parts.port:
                ports.append(parts.port)
        except ValueError:
            continue
    return list(dict.fromkeys(ports))
