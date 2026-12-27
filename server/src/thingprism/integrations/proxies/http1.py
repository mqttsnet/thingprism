"""The little HTTP/1.1 a forwarding proxy needs: heads, connection headers and message bodies."""

import asyncio
import contextlib

CHUNK = 64 * 1024
Headers = list[tuple[bytes, bytes]]

_HOP_BY_HOP = {b"connection", b"proxy-connection", b"proxy-authorization", b"keep-alive", b"upgrade", b"te"}


def parse_head(head: bytes) -> tuple[bytes, Headers]:
    """The first line and the headers, in their order."""
    line, *rows = head.rstrip(b"\r\n").split(b"\r\n")
    headers: Headers = []
    for row in rows:
        name, colon, value = row.partition(b":")
        if colon:
            headers.append((name.strip(), value.strip()))
    return line, headers


def closing_head(line: bytes, headers: Headers) -> bytes:
    """A head that says the connection ends with this message."""
    rows = [line, *(name + b": " + value for name, value in headers), b"Connection: close"]
    return b"\r\n".join(rows) + b"\r\n\r\n"


def end_to_end(headers: Headers) -> Headers:
    """The headers that belong to the message, without those about one connection (RFC 9110, 7.6.1)."""
    named = {
        token.strip().lower()
        for name, value in headers
        if name.lower() == b"connection"
        for token in value.split(b",")
    }
    return [(name, value) for name, value in headers if name.lower() not in _HOP_BY_HOP | named]


async def copy_body(headers: Headers, source: asyncio.StreamReader, target: asyncio.StreamWriter) -> None:
    """Exactly the request's body, so that nothing the client sends after it reaches this host."""
    lowered = {name.lower(): value for name, value in headers}
    with contextlib.suppress(OSError, ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        if b"chunked" in lowered.get(b"transfer-encoding", b"").lower():
            await _copy_chunks(source, target)
        else:
            await _copy_exactly(source, target, int(lowered.get(b"content-length", b"0")))
        await target.drain()


async def _copy_chunks(source: asyncio.StreamReader, target: asyncio.StreamWriter) -> None:
    while True:
        size_line = await source.readuntil(b"\r\n")
        target.write(size_line)
        size = int(size_line.split(b";")[0], 16)
        if size == 0:
            break
        await _copy_exactly(source, target, size + 2)
    # Trailers, up to the empty line that ends the message.
    while True:
        line = await source.readuntil(b"\r\n")
        target.write(line)
        if line == b"\r\n":
            return


async def _copy_exactly(source: asyncio.StreamReader, target: asyncio.StreamWriter, size: int) -> None:
    while size > 0:
        data = await source.read(min(size, CHUNK))
        if not data:
            return
        size -= len(data)
        target.write(data)
        await target.drain()
