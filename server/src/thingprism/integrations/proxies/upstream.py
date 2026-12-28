"""Connecting to a destination through a proxy: HTTP CONNECT, the same over TLS, and SOCKS5.

This is the only place that opens connections for proxied traffic, and it only ever connects to the
proxy itself. There is no code path to the destination, so a broken proxy cannot turn into a direct
connection. Destination names are passed on to the proxy and never resolved here.
"""

import asyncio
import ipaddress
import ssl

from thingprism.integrations.web.addresses import AddressRefused

from .endpoint import ProxyEndpoint, ProxyError, ProxyErrorCode, bracketed

Stream = tuple[asyncio.StreamReader, asyncio.StreamWriter]

MAX_HEAD = 64 * 1024
"""The longest request or response head accepted, in bytes."""

AUTH_REFUSED = "代理要求认证：用户名或密码不正确"
AUTH_MISSING = "代理要求认证：请填写用户名和密码"
WRONG_KIND = "代理的回应看不懂，检查类型（HTTP、HTTPS、SOCKS5）是否选对"

_SOCKS_REPLIES: dict[int, tuple[ProxyErrorCode, str]] = {
    1: ("target_unreachable", "代理连不上目标地址"),
    2: ("target_refused", "代理不允许连接这个地址"),
    3: ("target_unreachable", "代理那边的网络不通"),
    4: ("target_unreachable", "代理找不到目标地址"),
    5: ("target_unreachable", "目标地址拒绝了连接"),
    6: ("target_unreachable", "代理连接目标地址超时"),
    7: ("proxy_protocol", "这个代理不支持需要的连接方式"),
    8: ("proxy_protocol", "这个代理不支持这种地址"),
}


async def open_tunnel(endpoint: ProxyEndpoint, host: str, port: int, *, seconds: float) -> Stream:
    """A connection to ``host:port`` that runs through the proxy. Raises ``ProxyError``."""
    reader, writer = await open_proxy(endpoint, seconds=seconds)
    try:
        async with asyncio.timeout(seconds):
            if endpoint.kind == "socks5":
                await _socks_connect(endpoint, reader, writer, host, port)
            else:
                await _http_connect(endpoint, reader, writer, host, port)
    except TimeoutError:
        writer.transport.abort()
        raise ProxyError("proxy_timeout", "代理没有回应，等待超时") from None
    except (OSError, asyncio.IncompleteReadError):
        writer.transport.abort()
        raise ProxyError(
            "proxy_protocol", "代理断开了连接，检查类型（HTTP、HTTPS、SOCKS5）是否选对"
        ) from None
    except BaseException:
        writer.transport.abort()
        raise
    return reader, writer


async def open_proxy(endpoint: ProxyEndpoint, *, seconds: float) -> Stream:
    """A connection to the proxy itself, with TLS for an HTTPS proxy. Raises ``ProxyError``."""
    host = endpoint.host.strip("[]")
    tls = ssl.create_default_context() if endpoint.kind == "https" else None
    try:
        async with asyncio.timeout(seconds):
            found = await asyncio.to_thread(endpoint.addresses.addresses, host, endpoint.port)
            return await _first_that_answers(found, endpoint.port, tls, host if tls else None)
    except AddressRefused as exc:
        if exc.code == "address_unknown":
            raise ProxyError("proxy_unreachable", "找不到这个主机，检查地址是否写对") from None
        raise ProxyError("proxy_not_allowed", "这台服务器不允许使用这个地址上的代理") from None
    except TimeoutError:
        raise ProxyError("proxy_timeout", "连接代理超时，检查地址和端口") from None
    except ssl.SSLCertVerificationError:
        raise ProxyError("proxy_tls", "代理的加密证书不可信") from None
    except ssl.SSLError:
        raise ProxyError("proxy_protocol", "代理没有使用加密连接，类型应该是 HTTP 或 SOCKS5") from None
    except ConnectionRefusedError:
        raise ProxyError("proxy_unreachable", "对方拒绝连接，检查端口是否正确、代理是否在运行") from None
    except OSError:
        raise ProxyError("proxy_unreachable", "连不上代理，检查地址和网络") from None


async def _first_that_answers(
    addresses: list[str], port: int, tls: ssl.SSLContext | None, name: str | None
) -> Stream:
    """Many hosts have an IPv6 address that leads nowhere, so the next one is tried."""
    failure: OSError | None = None
    for address in addresses:
        try:
            return await asyncio.open_connection(address, port, ssl=tls, server_hostname=name, limit=MAX_HEAD)
        except ssl.SSLError:
            raise
        except OSError as exc:
            failure = failure or exc
    assert failure is not None  # noqa: S101 - there is at least one address
    raise failure


async def read_head(reader: asyncio.StreamReader) -> bytes:
    """Everything up to and including the empty line that ends an HTTP head."""
    try:
        return await reader.readuntil(b"\r\n\r\n")
    except asyncio.LimitOverrunError:
        raise ProxyError("proxy_protocol", WRONG_KIND) from None


def status_of(head: bytes) -> int:
    """The status code of an HTTP response head. Raises ``ProxyError`` when it is not one."""
    parts = head.split(b"\r\n", 1)[0].split(b" ", 2)
    if len(parts) < 2 or not parts[0].startswith(b"HTTP/") or not parts[1].isdigit():
        raise ProxyError("proxy_protocol", WRONG_KIND)
    return int(parts[1])


async def _http_connect(
    endpoint: ProxyEndpoint, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, host: str, port: int
) -> None:
    target = f"{bracketed(host)}:{port}"
    lines = [f"CONNECT {target} HTTP/1.1", f"Host: {target}"]
    if auth := endpoint.basic_auth:
        lines.append(f"Proxy-Authorization: {auth}")
    writer.write("\r\n".join([*lines, "", ""]).encode("latin-1"))
    await writer.drain()
    status = status_of(await read_head(reader))
    if 200 <= status < 300:
        return
    if status == 407:
        raise ProxyError("proxy_auth", AUTH_REFUSED if endpoint.username else AUTH_MISSING)
    if status in (401, 403):
        raise ProxyError("target_refused", f"代理不允许连接这个地址（返回 {status}）")
    if status in (400, 404, 405, 501):
        raise ProxyError("proxy_protocol", f"对方不像是代理（返回 {status}），检查地址和类型")
    raise ProxyError("target_unreachable", f"代理连不上目标地址（返回 {status}）")


async def _socks_connect(
    endpoint: ProxyEndpoint, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, host: str, port: int
) -> None:
    writer.write(b"\x05\x02\x00\x02" if endpoint.username else b"\x05\x01\x00")
    await writer.drain()
    version, method = await reader.readexactly(2)
    if version != 5:
        raise ProxyError("proxy_protocol", "对方不是 SOCKS5 代理，检查类型是否选对")
    if method == 2 and endpoint.username:
        writer.write(_socks_login(endpoint.username, endpoint.password or ""))
        await writer.drain()
        _, status = await reader.readexactly(2)
        if status != 0:
            raise ProxyError("proxy_auth", AUTH_REFUSED)
    elif method != 0:
        raise ProxyError("proxy_auth", AUTH_REFUSED if endpoint.username else AUTH_MISSING)
    writer.write(b"\x05\x01\x00" + _socks_address(host) + port.to_bytes(2, "big"))
    await writer.drain()
    version, reply, _, kind = await reader.readexactly(4)
    if version != 5:
        raise ProxyError("proxy_protocol", WRONG_KIND)
    if reply != 0:
        raise ProxyError(*_SOCKS_REPLIES.get(reply, _SOCKS_REPLIES[1]))
    # The address the proxy connected from follows; it is read to get it out of the way.
    if kind == 1:
        await reader.readexactly(4 + 2)
    elif kind == 4:
        await reader.readexactly(16 + 2)
    elif kind == 3:
        size = await reader.readexactly(1)
        await reader.readexactly(size[0] + 2)
    else:
        raise ProxyError("proxy_protocol", WRONG_KIND)


def _socks_login(username: str, password: str) -> bytes:
    """RFC 1929: both fields carry their length in one byte."""
    user, secret = username.encode(), password.encode()
    if len(user) > 255 or len(secret) > 255:
        raise ProxyError("proxy_auth", "SOCKS5 代理的用户名和密码各不能超过 255 字节")
    return bytes([1, len(user)]) + user + bytes([len(secret)]) + secret


def _socks_address(host: str) -> bytes:
    try:
        address = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        name = host.encode("latin-1", "replace")
        if not 0 < len(name) < 256:
            raise ProxyError("target_refused", "请求的地址不正确") from None
        return bytes([3, len(name)]) + name
    return (b"\x01" if address.version == 4 else b"\x04") + address.packed
