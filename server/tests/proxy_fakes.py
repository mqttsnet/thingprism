"""Stand-in proxies and a stand-in website on loopback, for the proxy tests.

The proxies lead every request to one website, whatever name was asked for, and remember what they
were asked. Nothing leaves this machine.
"""

import base64
import contextlib
import datetime
import ipaddress
import re
import socket
import ssl
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

USER, PASSWORD = "u1", "p@ss:word"


@dataclass
class Site:
    """A website that says what it was asked."""

    port: int
    requests: list[tuple[str, str, dict[str, str], bytes]] = field(default_factory=list)
    """Method, path, headers (lower-case names) and body of every request."""
    replies: dict[str, tuple[int, bytes]] = field(default_factory=dict)
    """Status and JSON body by path; any other path answers ``hello``."""


@contextlib.contextmanager
def site(tls: ssl.SSLContext | None = None) -> Iterator[Site]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _answer(self) -> None:
            if "chunked" in self.headers.get("transfer-encoding", ""):
                body = b""
                while size := int(self.rfile.readline().strip(), 16):
                    body += self.rfile.read(size)
                    self.rfile.readline()
                self.rfile.readline()
            else:
                body = self.rfile.read(int(self.headers.get("content-length") or 0))
            headers = {k.lower(): v for k, v in self.headers.items()}
            # An HTTP proxy passes the whole address on; a real server takes both forms, too.
            target = re.sub("^http://[^/]*", "", self.path) or "/"
            state.requests.append((self.command, target, headers, body))
            path = target.split("?")[0]
            status, data = state.replies.get(path, (200, b"hello"))
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = _answer

        def log_message(self, format: str, *args: object) -> None:
            pass

    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, request: object, client_address: object) -> None:
            pass  # refused TLS handshakes are part of the tests

    server = Server(("127.0.0.1", 0), Handler)
    if tls is not None:
        server.socket = tls.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    state = Site(server.server_address[1])
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()


@dataclass
class FakeProxy:
    port: int
    asked: list[str] = field(default_factory=list)
    """``host:port`` of every destination it was asked for."""
    heads: list[bytes] = field(default_factory=list)
    refuse: str | int | None = None
    """An HTTP status, or a SOCKS reply code, to answer instead of connecting."""


def _serve(handle: Callable[[socket.socket, FakeProxy], None], tls: ssl.SSLContext | None) -> FakeProxy:
    listener = socket.create_server(("127.0.0.1", 0))
    state = FakeProxy(listener.getsockname()[1])

    def one(client: socket.socket) -> None:
        with contextlib.suppress(OSError):
            if tls is not None:
                client = tls.wrap_socket(client, server_side=True)
            with client:
                client.settimeout(10)
                handle(client, state)

    def accept() -> None:
        while True:
            try:
                client, _ = listener.accept()
            except OSError:
                return
            threading.Thread(target=one, args=(client,), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()
    _LISTENERS[state.port] = listener
    return state


_LISTENERS: dict[int, socket.socket] = {}


def stop(proxy: FakeProxy) -> None:
    listener = _LISTENERS.pop(proxy.port, None)
    if listener is not None:
        # Closing alone leaves the thread that waits in accept() holding the port.
        with contextlib.suppress(OSError):
            listener.shutdown(socket.SHUT_RDWR)
        listener.close()


@contextlib.contextmanager
def http_proxy(
    site_port: int, *, auth: bool = False, tls: ssl.SSLContext | None = None
) -> Iterator[FakeProxy]:
    """An HTTP proxy (HTTPS with ``tls``); ``auth`` makes it want ``USER`` and ``PASSWORD``."""
    expected = b"Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode())

    def handle(client: socket.socket, state: FakeProxy) -> None:
        head = b""
        while b"\r\n\r\n" not in head:
            data = client.recv(1)
            if not data:
                return
            head += data
        state.heads.append(head)
        method, target, _ = head.split(b"\r\n", 1)[0].split(b" ")
        if auth and expected not in head:
            client.sendall(b"HTTP/1.1 407 Nope\r\nContent-Length: 0\r\n\r\n")
            return
        if state.refuse:
            client.sendall(f"HTTP/1.1 {state.refuse} No\r\nContent-Length: 0\r\n\r\n".encode())
            return
        with socket.create_connection(("127.0.0.1", site_port), timeout=10) as upstream:
            if method == b"CONNECT":
                state.asked.append(target.decode())
                client.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
            else:
                state.asked.append(target.decode().split("/")[2])
                upstream.sendall(head)
            pump(client, upstream)

    state = _serve(handle, tls)
    try:
        yield state
    finally:
        stop(state)


@contextlib.contextmanager
def socks_proxy(site_port: int, *, auth: bool = False) -> Iterator[FakeProxy]:
    def handle(client: socket.socket, state: FakeProxy) -> None:
        _, count = _exactly(client, 2)
        methods = _exactly(client, count)
        method = 2 if auth else 0
        if method not in methods:
            client.sendall(b"\x05\xff")
            return
        client.sendall(bytes([5, method]))
        if auth:
            _, size = _exactly(client, 2)
            user = _exactly(client, size)
            secret = _exactly(client, _exactly(client, 1)[0])
            fits = (user.decode(), secret.decode()) == (USER, PASSWORD)
            client.sendall(b"\x01\x00" if fits else b"\x01\x01")
            if not fits:
                return
        _, _, _, kind = _exactly(client, 4)
        if kind == 3:
            host = _exactly(client, _exactly(client, 1)[0]).decode()
        else:
            host = str(ipaddress.ip_address(_exactly(client, 4 if kind == 1 else 16)))
        port = int.from_bytes(_exactly(client, 2), "big")
        state.asked.append(f"{host}:{port}")
        reply = int(state.refuse or 0)
        client.sendall(bytes([5, reply, 0, 1]) + bytes(6))
        if reply:
            return
        with socket.create_connection(("127.0.0.1", site_port), timeout=10) as upstream:
            pump(client, upstream)

    state = _serve(handle, None)
    try:
        yield state
    finally:
        stop(state)


def _exactly(sock: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise OSError("closed")
        data += chunk
    return data


def pump(a: socket.socket, b: socket.socket) -> None:
    def copy(source: socket.socket, target: socket.socket) -> None:
        with contextlib.suppress(OSError):
            while data := source.recv(65536):
                target.sendall(data)
            target.shutdown(socket.SHUT_WR)

    back = threading.Thread(target=copy, args=(b, a), daemon=True)
    back.start()
    copy(a, b)
    back.join(10)


def certificate(folder: Path, *names: str) -> tuple[ssl.SSLContext, ssl.SSLContext]:
    """A self-signed certificate for ``names`` and 127.0.0.1: contexts for the server and a client
    that trusts it."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")])
    now = datetime.datetime.now(datetime.UTC)
    alternatives = [x509.DNSName(n) for n in names] + [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName(alternatives), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(key, hashes.SHA256())
    )
    path = folder / "cert.pem"
    path.write_bytes(
        cert.public_bytes(serialization.Encoding.PEM)
        + key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(path)
    client = ssl.create_default_context(cafile=str(path))
    return server, client


def free_port() -> int:
    """A loopback port nothing listens on."""
    with socket.create_server(("127.0.0.1", 0)) as sock:
        return sock.getsockname()[1]
