"""Phone access on the local network: the machine's addresses a phone could use, and a second
listener that serves the same app on every interface while phone access is on.

A desktop or source install listens on ``127.0.0.1`` only. When a super admin turns on 允许手机连接,
``PhoneListener`` opens ``0.0.0.0:<port>`` in the same process (no restart) and closes it again when
it is turned off. The listener is plain HTTP: on the local network nothing encrypts it, over
Tailscale the tunnel does.
"""

import ctypes
import ipaddress
import logging
import socket
import sys
import threading
import time
from dataclasses import dataclass
from typing import Literal

import uvicorn
from starlette.types import ASGIApp

log = logging.getLogger("thingprism")

LAN_NETWORKS = tuple(ipaddress.ip_network(n) for n in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12"))
TAILSCALE_NETWORK = ipaddress.ip_network("100.64.0.0/10")
"""Tailscale gives each device an address in the carrier-grade NAT range (RFC 6598)."""

_BSD = sys.platform == "darwin" or sys.platform.startswith(("freebsd", "openbsd", "netbsd"))
_IFF_UP = 0x1
START_TIMEOUT = 5.0
STOP_TIMEOUT = 8.0


@dataclass(frozen=True, slots=True)
class LocalAddress:
    ip: str
    kind: Literal["lan", "tailscale"]
    interface: str = ""


def classify(ip: str) -> Literal["lan", "tailscale"] | None:
    """``lan`` for a private IPv4 address, ``tailscale`` for one in 100.64.0.0/10, else None."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return None
    if address.version != 4:
        return None
    if address in TAILSCALE_NETWORK:
        return "tailscale"
    if any(address in network for network in LAN_NETWORKS):
        return "lan"
    return None


def local_addresses() -> list[LocalAddress]:
    """This machine's private IPv4 addresses (local network first, then Tailscale)."""
    named: dict[str, str] = {}
    for ip, interface in _interface_addresses():
        named.setdefault(ip, interface)
    for ip in _routed_addresses():
        named.setdefault(ip, "")
    found = [LocalAddress(ip, kind, named[ip]) for ip in named if (kind := classify(ip)) is not None]
    order = {"192": 0, "10.": 1, "172": 2}
    return sorted(found, key=lambda a: (a.kind == "tailscale", order.get(a.ip[:3], 3), a.ip))


class _Ifaddrs(ctypes.Structure):
    pass


# The leading fields of ``struct ifaddrs``, the same on Linux and the BSDs (macOS).
_Ifaddrs._fields_ = [
    ("ifa_next", ctypes.POINTER(_Ifaddrs)),
    ("ifa_name", ctypes.c_char_p),
    ("ifa_flags", ctypes.c_uint),
    ("ifa_addr", ctypes.c_void_p),
    ("ifa_netmask", ctypes.c_void_p),
]


def _interface_addresses() -> list[tuple[str, str]]:
    """IPv4 addresses of the interfaces that are up, with their names (``getifaddrs``)."""
    if sys.platform == "win32":
        try:
            infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        except OSError:
            return []
        return [(str(info[4][0]), "") for info in infos]
    try:
        libc = ctypes.CDLL(None)
        getifaddrs, freeifaddrs = libc.getifaddrs, libc.freeifaddrs
    except (OSError, AttributeError):
        return []
    head = ctypes.POINTER(_Ifaddrs)()
    if getifaddrs(ctypes.byref(head)) != 0:
        return []
    found: list[tuple[str, str]] = []
    try:
        node = head
        while node:
            entry = node.contents
            if entry.ifa_addr and entry.ifa_flags & _IFF_UP:
                raw = ctypes.string_at(entry.ifa_addr, 8)
                # sockaddr: BSD has a length byte, then the family; Linux a 16-bit family.
                family = raw[1] if _BSD else int.from_bytes(raw[:2], sys.byteorder)
                if family == socket.AF_INET:
                    name = (entry.ifa_name or b"").decode(errors="replace")
                    found.append((socket.inet_ntoa(raw[4:8]), name))
            node = entry.ifa_next
    finally:
        freeifaddrs(head)
    return found


def _routed_addresses() -> list[str]:
    """The source address the system would use towards each kind of network. Connecting a UDP
    socket sends nothing; it only picks a route."""
    found: list[str] = []
    for target in ("192.168.255.255", "10.255.255.255", "172.31.255.255", "100.100.100.100", "192.0.2.1"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                probe.connect((target, 9))
                found.append(str(probe.getsockname()[0]))
        except OSError:
            continue
    return found


class PortUnavailable(Exception):
    """The port is taken by another program (or this one), or may not be opened."""

    def __init__(self, port: int, reason: str) -> None:
        super().__init__(f"port {port}: {reason}")
        self.port = port
        self.reason = reason


class PhoneListener:
    """Serves ``app`` on ``0.0.0.0:<port>`` from a thread of its own while started.

    The app's lifespan belongs to the main server, so this server runs without one. ``error``
    keeps why the last start failed (``port_in_use``), for the settings page.
    """

    def __init__(self, app: ASGIApp, *, forwarded_allow_ips: str) -> None:
        self._app = app
        self._forwarded = forwarded_allow_ips
        self._lock = threading.Lock()
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self._socket: socket.socket | None = None
        self._port: int | None = None
        self.error: str | None = None

    @property
    def running(self) -> bool:
        return self._server is not None and self._thread is not None and self._thread.is_alive()

    @property
    def port(self) -> int | None:
        return self._port if self.running else None

    def start(self, port: int) -> None:
        """Listen on ``port`` (moving there if another port is open). Raises ``PortUnavailable``."""
        with self._lock:
            if self.running and self._port == port:
                return
            self._stop()
            try:
                sock = _bind(port)
            except PortUnavailable as exc:
                self.error = exc.reason
                raise
            config = uvicorn.Config(
                self._app,
                lifespan="off",
                log_config=None,
                proxy_headers=True,
                forwarded_allow_ips=self._forwarded,
                timeout_graceful_shutdown=3,
            )
            server = uvicorn.Server(config)
            thread = threading.Thread(
                target=server.run, kwargs={"sockets": [sock]}, name=f"phone-listener-{port}", daemon=True
            )
            thread.start()
            deadline = time.monotonic() + START_TIMEOUT
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            if not server.started:
                server.should_exit = True
                thread.join(STOP_TIMEOUT)
                sock.close()
                self.error = "start_failed"
                raise PortUnavailable(port, "start_failed")
            self._server, self._thread, self._socket, self._port = server, thread, sock, port
            self.error = None
            log.warning("Phone access is on: serving ThingPrism on 0.0.0.0:%s for the local network", port)

    def stop(self) -> None:
        with self._lock:
            if self._server is not None:
                log.info("Phone access is off: closed port %s", self._port)
            self._stop()
            self.error = None

    def _stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(STOP_TIMEOUT)
        if self._socket is not None:
            self._socket.close()
        self._server, self._thread, self._socket, self._port = None, None, None, None


def _bind(port: int) -> socket.socket:
    # macOS lets a wildcard socket share a port with one bound to 127.0.0.1, so look first.
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            raise PortUnavailable(port, "port_in_use")
    except OSError:
        pass
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)  # type: ignore[attr-defined]
        else:
            # Lets the port be opened again right after it was closed (connections in TIME_WAIT).
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0", port))  # noqa: S104 - what 允许手机连接 asks for
        sock.listen(128)
    except PermissionError as exc:
        sock.close()
        raise PortUnavailable(port, "port_forbidden") from exc
    except OSError as exc:
        sock.close()
        raise PortUnavailable(port, "port_in_use") from exc
    return sock
