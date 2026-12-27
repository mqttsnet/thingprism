"""A local HTTP proxy in front of the real one, so that tools never see where or how to sign in.

Claude Code does not support SOCKS5, Chromium does not support SOCKS5 with a password, and every tool
reads other variables. All of them support a plain HTTP proxy on this machine, so each account gets
its own relay:

    tool ──HTTP──▶ Relay on 127.0.0.1 ──with password──▶ HTTP, HTTPS or SOCKS5 proxy

It listens on loopback only, resolves no names, refuses destinations on this machine and its local
network, and answers 502 when the proxy is down. It has no way to connect to a destination itself
(see ``upstream``). Other programs on the computer cannot borrow it: with ``secret=True`` a random
password is needed, which tools and web views under our control can send (``username``, ``password``);
a browser or a desktop app started with ``--proxy-server`` cannot, and is known by its process instead
(``family``).
"""

import asyncio
import contextlib
import hmac
import logging
import secrets
from urllib.parse import urlsplit

from . import background
from .endpoint import ProxyEndpoint, ProxyError, basic, bracketed
from .family import Family
from .http1 import CHUNK, Headers, closing_head, copy_body, end_to_end, parse_head
from .local_networks import is_local
from .upstream import AUTH_REFUSED, MAX_HEAD, Stream, open_proxy, open_tunnel, read_head, status_of

log = logging.getLogger("thingprism.proxies")

CONNECT_TIMEOUT = 20.0
HEAD_TIMEOUT = 60.0
"""How long a client may stay silent before its first request (browsers open connections in advance)."""
LINGER = 60.0
"""How long the other direction may be silent once one side has finished sending."""
USER = "tp"
NOT_YOURS = "这个本机代理只给 ThingPrism 启动的程序使用"

_REASONS = {400: "Bad Request", 403: "Forbidden", 407: "Proxy Authentication Required", 502: "Bad Gateway"}


class Relay:
    """Listens from the moment it is created until ``close``. Safe to use from any thread.

    ``port`` and ``token`` are chosen freely unless given; a relay that comes back after a restart
    takes the ones its tool already knows. A port in use raises ``OSError``.
    """

    def __init__(
        self,
        endpoint: ProxyEndpoint,
        *,
        secret: bool = True,
        family: Family | None = None,
        port: int = 0,
        token: str | None = None,
        allow_local: bool = False,
        connect_timeout: float = CONNECT_TIMEOUT,
    ) -> None:
        self.endpoint = endpoint
        self.last_error: ProxyError | None = None
        """Why the latest connection failed through the proxy's fault; ``None`` once one works again."""
        self._token = (token or secrets.token_urlsafe(24)) if secret else None
        self._expected = basic(USER, self._token).encode() if self._token else None
        self._family = family
        self.strangers = 0
        """How many connections of other programs were turned away."""
        self._allow_local = allow_local
        self._timeout = connect_timeout
        self._open: set[asyncio.StreamWriter] = set()
        self._held: ProxyError | None = None
        self._closed = False
        self._server = background.run(self._start(port))
        self.port: int = self._server.sockets[0].getsockname()[1]

    @property
    def server(self) -> str:
        """The address without the password, e.g. for ``--proxy-server``."""
        return f"http://127.0.0.1:{self.port}"

    @property
    def url(self) -> str:
        """The address for ``HTTPS_PROXY`` and the like, with the one-time password if there is one."""
        return f"http://{USER}:{self._token}@127.0.0.1:{self.port}" if self._token else self.server

    @property
    def username(self) -> str | None:
        return USER if self._token else None

    @property
    def password(self) -> str | None:
        return self._token

    def hold(self, text: str) -> None:
        """Let nothing through any more, for example because the exit moved to another country, and cut
        what is open. Requests are answered with ``text`` (Chinese) until ``resume``."""
        self._held = ProxyError("proxy_held", text)
        background.run(self._cut())

    def resume(self) -> None:
        self._held = None

    def close(self) -> None:
        """Stop listening and cut every open connection."""
        if not self._closed:
            self._closed = True
            background.run(self._stop())

    def __enter__(self) -> "Relay":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # ------------------------------------------------------------ on the event loop

    async def _start(self, port: int) -> asyncio.Server:
        return await asyncio.start_server(self._serve, "127.0.0.1", port, limit=MAX_HEAD)

    async def _stop(self) -> None:
        self._server.close()
        await self._cut()

    async def _cut(self) -> None:
        for writer in list(self._open):
            writer.transport.abort()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._open.add(writer)
        try:
            async with asyncio.timeout(HEAD_TIMEOUT):
                head = await read_head(reader)
            if not await self._is_welcome(writer):
                self.strangers += 1
                await _answer(writer, 403, NOT_YOURS, "relay_auth")
                return
            await self._request(head, reader, writer)
        except ProxyError as exc:
            if exc.is_proxy_fault:
                self.last_error = exc
            log.debug("relay: %s", exc.code)
            await _answer(writer, 403 if exc.code == "target_refused" else 502, exc.text, exc.code)
        except (OSError, asyncio.IncompleteReadError):
            pass  # the client went away, or never sent a request (TimeoutError is an OSError)
        finally:
            self._open.discard(writer)
            writer.close()

    async def _is_welcome(self, writer: asyncio.StreamWriter) -> bool:
        """Asked once per connection: it cannot change hands without its program."""
        if self._family is None:
            return True
        port: int = writer.get_extra_info("peername")[1]
        return await asyncio.to_thread(self._family.owns, port, self.port)

    async def _request(self, head: bytes, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        line, headers = parse_head(head)
        method, _, rest = line.partition(b" ")
        target, _, version = rest.rpartition(b" ")
        if not target or not version.startswith(b"HTTP/1."):
            await _answer(writer, 400, "请求看不懂", "bad_request")
        elif self._expected is not None and not _authorised(headers, self._expected):
            challenge = b'Proxy-Authenticate: Basic realm="ThingPrism"\r\n'
            await _answer(writer, 407, NOT_YOURS, "relay_auth", challenge)
        elif self._held is not None:
            raise self._held
        elif method == b"CONNECT":
            host, port = _split_target(target.decode("latin-1"))
            self._check(host)
            upstream = await open_tunnel(self.endpoint, host, port, seconds=self._timeout)
            self.last_error = None
            writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            await self._pipe((reader, writer), upstream)
        elif target.lower().startswith(b"http://"):
            await self._forward(method, target.decode("latin-1"), headers, (reader, writer))
        else:
            await _answer(writer, 400, "这里是代理，不是网站", "bad_request")

    def _check(self, host: str) -> None:
        if not self._allow_local and is_local(host):
            raise ProxyError("target_refused", "不通过代理访问本机和局域网地址")

    async def _pipe(self, client: Stream, upstream: Stream) -> None:
        """Copy both ways until both sides are done."""
        self._open.add(upstream[1])
        moved = [0]
        tasks = {
            asyncio.create_task(_copy(client[0], upstream[1], moved)),
            asyncio.create_task(_copy(upstream[0], client[1], moved)),
        }
        try:
            _, waiting = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            while waiting:
                before = moved[0]
                _, waiting = await asyncio.wait(waiting, timeout=LINGER)
                if waiting and moved[0] == before:
                    break
        finally:
            for task in tasks:
                task.cancel()
            self._open.discard(upstream[1])
            upstream[1].close()

    async def _forward(self, method: bytes, target: str, headers: Headers, client: Stream) -> None:
        """One plain HTTP request. The connection carries no second one: the next request may be for
        another host, and keeping them apart would mean following every response."""
        host, port, path = _split_url(target)
        self._check(host)
        kept = end_to_end(headers)
        if not any(name.lower() == b"host" for name, _ in kept):
            authority = bracketed(host) + (f":{port}" if port != 80 else "")
            kept.insert(0, (b"Host", authority.encode("latin-1")))
        if self.endpoint.kind == "socks5":
            upstream = await open_tunnel(self.endpoint, host, port, seconds=self._timeout)
            target = path
        else:
            upstream = await open_proxy(self.endpoint, seconds=self._timeout)
            if auth := self.endpoint.basic_auth:
                kept.append((b"Proxy-Authorization", auth.encode()))
        self._open.add(upstream[1])
        body: asyncio.Task[None] | None = None
        try:
            upstream[1].write(closing_head(b" ".join((method, target.encode("latin-1"), b"HTTP/1.1")), kept))
            body = asyncio.create_task(copy_body(headers, client[0], upstream[1]))
            await self._respond(upstream[0], client[1])
        finally:
            if body is not None:
                body.cancel()
            self._open.discard(upstream[1])
            upstream[1].close()

    async def _respond(self, source: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Pass the response on, telling the client that the connection ends with it."""
        while True:
            try:
                head = await read_head(source)
            except (OSError, asyncio.IncompleteReadError):
                raise ProxyError("proxy_protocol", "代理断开了连接，没有回应") from None
            status = status_of(head)
            if status == 407:
                # Passed on, it would make the browser ask the user for the proxy's password.
                raise ProxyError("proxy_auth", AUTH_REFUSED)
            if status >= 200:
                break
            writer.write(head)  # 100 Continue and the like come before the real response
        self.last_error = None
        line, headers = parse_head(head)
        writer.write(closing_head(line, end_to_end(headers)))
        await _copy(source, writer, [0])


def _authorised(headers: Headers, expected: bytes) -> bool:
    return any(
        name.lower() == b"proxy-authorization" and hmac.compare_digest(value, expected)
        for name, value in headers
    )


def _split_target(target: str) -> tuple[str, int]:
    """``host:port`` of a CONNECT request."""
    host, colon, port = target.rpartition(":")
    host = host.strip("[]")
    if not colon or not host or not port.isdigit() or not 0 < int(port) < 65536:
        raise ProxyError("target_refused", "请求的地址不正确")
    return host, int(port)


def _split_url(url: str) -> tuple[str, int, str]:
    """Host, port and path of an absolute ``http://`` address."""
    refused = ProxyError("target_refused", "请求的地址不正确")
    try:
        parts = urlsplit(url)
        port = parts.port or 80
    except ValueError:
        raise refused from None
    if not parts.hostname:
        raise refused
    return parts.hostname, port, (parts.path or "/") + (f"?{parts.query}" if parts.query else "")


async def _answer(
    writer: asyncio.StreamWriter, status: int, text: str, code: str, extra: bytes = b""
) -> None:
    body = text.encode()
    head = (
        f"HTTP/1.1 {status} {_REASONS[status]}\r\nContent-Type: text/plain; charset=utf-8\r\n"
        f"Content-Length: {len(body)}\r\nX-ThingPrism-Error: {code}\r\nConnection: close\r\n"
    )
    with contextlib.suppress(OSError):
        writer.write(head.encode() + extra + b"\r\n" + body)
        await writer.drain()


async def _copy(source: asyncio.StreamReader, target: asyncio.StreamWriter, moved: list[int]) -> None:
    with contextlib.suppress(OSError):
        while data := await source.read(CHUNK):
            moved[0] += len(data)
            target.write(data)
            await target.drain()
        if target.can_write_eof():
            target.write_eof()
