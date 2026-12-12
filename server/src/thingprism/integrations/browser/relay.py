"""A local SOCKS5 relay that signs in to an upstream SOCKS5 proxy for the browser.

Chromium speaks SOCKS5 only without a username and password. For an environment whose SOCKS5
proxy needs them, the browser gets ``socks5://127.0.0.1:<port>`` of this relay instead. For each
connection the browser opens, the relay opens one to the upstream proxy, signs in (RFC 1929), asks
for the same destination and then copies bytes both ways. Names are passed on and never resolved
here, so DNS goes through the proxy, as it does with Chromium's own SOCKS5.

The relay refuses destinations on this machine or its local network: a platform page has no
business there. It listens on loopback only and lives as long as the browser that uses it.
"""

import contextlib
import ipaddress
import logging
import socket
import threading

log = logging.getLogger("thingprism.browser")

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
addresses. They are the ranges Chromium keeps public pages away from."""

SUCCEEDED, FAILED, NOT_ALLOWED, UNSUPPORTED_COMMAND, UNSUPPORTED_ADDRESS = 0, 1, 2, 7, 8


def is_local(host: str) -> bool:
    """Whether ``host``, a name or an address, is this machine or its local network.

    Only ``localhost`` names and literal addresses are recognized; other names are not resolved.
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


class _Refused(Exception):
    def __init__(self, code: int, reason: str) -> None:
        super().__init__(reason)
        self.code = code


def _read(sock: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise ConnectionError("connection closed during the SOCKS handshake")
        data += chunk
    return data


def _reply(code: int) -> bytes:
    return bytes([5, code, 0, 1]) + bytes(6)


def _login(username: str, password: str) -> bytes:
    user, secret = username.encode(), password.encode()
    if not 0 < len(user) < 256 or len(secret) > 255:
        raise ValueError("SOCKS5 代理的用户名和密码各不能超过 255 字节")
    return bytes([1, len(user)]) + user + bytes([len(secret)]) + secret


class SocksRelay:
    """Started with the browser, closed with it; ``server`` is the address to give Chromium."""

    def __init__(self, host: str, port: int, username: str, password: str, *, timeout: float = 20.0) -> None:
        self.upstream = (host, port)
        self._login = _login(username, password)
        self._timeout = timeout
        self._lock = threading.Lock()
        self._open: set[socket.socket] = set()
        self._closed = False
        self._listener = socket.create_server(("127.0.0.1", 0))
        self._listener.settimeout(1.0)
        self.port: int = self._listener.getsockname()[1]
        threading.Thread(target=self._accept, name="socks-relay", daemon=True).start()

    @property
    def server(self) -> str:
        return f"socks5://127.0.0.1:{self.port}"

    def close(self) -> None:
        with self._lock:
            self._closed = True
            sockets = list(self._open)
            self._open.clear()
        with contextlib.suppress(OSError):
            self._listener.close()
        for sock in sockets:
            with contextlib.suppress(OSError):
                sock.close()

    def _track(self, sock: socket.socket) -> bool:
        with self._lock:
            if self._closed:
                return False
            self._open.add(sock)
            return True

    def _forget(self, sock: socket.socket | None) -> None:
        if sock is None:
            return
        with self._lock:
            self._open.discard(sock)
        with contextlib.suppress(OSError):
            sock.close()

    def _accept(self) -> None:
        while not self._closed:
            try:
                client, _ = self._listener.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            threading.Thread(target=self._serve, args=(client,), name="socks-relay-conn", daemon=True).start()

    def _serve(self, client: socket.socket) -> None:
        upstream: socket.socket | None = None
        if not self._track(client):
            client.close()
            return
        try:
            client.settimeout(self._timeout)
            request = self._request(client)
            if request is None:
                return
            upstream = self._connect(request)
            if not self._track(upstream):
                return
            client.sendall(_reply(SUCCEEDED))
            client.settimeout(None)
            upstream.settimeout(None)
            _pipe(client, upstream)
        except _Refused as exc:
            log.info("SOCKS relay: %s", exc)
            with contextlib.suppress(OSError):
                client.sendall(_reply(exc.code))
        except (OSError, ValueError) as exc:
            log.debug("SOCKS relay connection ended: %s", exc)
        finally:
            self._forget(upstream)
            self._forget(client)

    def _request(self, client: socket.socket) -> bytes | None:
        """Read the browser's greeting and request; the request to pass on, or None after a refusal."""
        version, count = _read(client, 2)
        methods = _read(client, count)
        if version != 5:
            return None
        if 0 not in methods:
            client.sendall(b"\x05\xff")
            return None
        client.sendall(b"\x05\x00")
        version, command, _, kind = _read(client, 4)
        if kind == 1:
            raw = _read(client, 4)
            host = socket.inet_ntop(socket.AF_INET, raw)
        elif kind == 3:
            size = _read(client, 1)
            name = _read(client, size[0])
            raw, host = size + name, name.decode("ascii", errors="replace")
        elif kind == 4:
            raw = _read(client, 16)
            host = socket.inet_ntop(socket.AF_INET6, raw)
        else:
            raise _Refused(UNSUPPORTED_ADDRESS, f"address type {kind} is not supported")
        port = _read(client, 2)
        if command != 1:
            raise _Refused(UNSUPPORTED_COMMAND, f"command {command} is not supported")
        if is_local(host):
            raise _Refused(NOT_ALLOWED, f"refused {host}: not this machine or its local network")
        return bytes([5, 1, 0, kind]) + raw + port

    def _connect(self, request: bytes) -> socket.socket:
        """Open the upstream connection, sign in and ask for the destination."""
        upstream = socket.create_connection(self.upstream, timeout=self._timeout)
        try:
            upstream.sendall(b"\x05\x02\x00\x02")
            version, method = _read(upstream, 2)
            if version != 5 or method not in (0, 2):
                raise _Refused(FAILED, "the upstream proxy takes no username and password")
            if method == 2:
                upstream.sendall(self._login)
                _, status = _read(upstream, 2)
                if status != 0:
                    raise _Refused(FAILED, "the upstream proxy refused the username or password")
            upstream.sendall(request)
            _, code, _, kind = _read(upstream, 4)
            if kind == 1:
                _read(upstream, 4 + 2)
            elif kind == 4:
                _read(upstream, 16 + 2)
            elif kind == 3:
                _read(upstream, _read(upstream, 1)[0] + 2)
            else:
                raise _Refused(FAILED, f"the upstream proxy answered with address type {kind}")
            if code != SUCCEEDED:
                raise _Refused(code, f"the upstream proxy could not connect (reply {code})")
            return upstream
        except BaseException:
            upstream.close()
            raise


def _pipe(a: socket.socket, b: socket.socket) -> None:
    back = threading.Thread(target=_copy, args=(b, a), name="socks-relay-copy", daemon=True)
    back.start()
    _copy(a, b)
    back.join()


def _copy(source: socket.socket, target: socket.socket) -> None:
    try:
        while data := source.recv(65536):
            target.sendall(data)
    except OSError:
        pass
    finally:
        with contextlib.suppress(OSError):
            target.shutdown(socket.SHUT_WR)
