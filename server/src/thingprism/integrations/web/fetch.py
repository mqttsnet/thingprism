"""Read a web page the user pointed at, from public addresses only (SSRF protection).

The host name is resolved once, every address must be public, and the connection goes to that
checked address (TLS still verifies the certificate for the host name). Redirects are followed by
hand and checked the same way, so neither a redirect nor DNS rebinding can reach the server's own
network, a cloud metadata endpoint or a container next to it.
"""

import ipaddress
import socket
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx2

Resolver = Callable[..., list[tuple[Any, ...]]]
MAX_REDIRECTS = 5
MAX_BYTES = 10 * 1024 * 1024
TIMEOUT = httpx2.Timeout(15.0)
USER_AGENT = "ThingPrism (reads a page a user saved as a source)"


class FetchError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class Page:
    url: str
    """Final address after redirects."""
    media_type: str
    content: bytes


def check_url(url: str) -> str:
    """Return ``url`` if it is an absolute http(s) address without credentials."""
    url = url.strip()
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise FetchError("invalid_url", "链接格式不正确") from None
    if parts.scheme not in {"http", "https"} or not parts.hostname or len(url) > 2048:
        raise FetchError("invalid_url", "只支持 http 或 https 开头的完整链接")
    if parts.username is not None or parts.password is not None or port == 0:
        raise FetchError("invalid_url", "链接格式不正确")
    return urlunsplit(parts._replace(fragment=""))


def public_address(host: str, port: int, resolver: Resolver = socket.getaddrinfo) -> str:
    """Resolve ``host`` and return one address, refusing if any address is not public."""
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        found = [str(literal)]
    else:
        try:
            found = [str(info[4][0]) for info in resolver(host, port, type=socket.SOCK_STREAM)]
        except (OSError, UnicodeError):
            raise FetchError("unresolvable", "找不到这个网站，请检查链接") from None
    addresses = []
    for value in found:
        address = ipaddress.ip_address(value.split("%")[0])
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        if not address.is_global or address.is_multicast:
            raise FetchError("not_public", "只能读取公网上的网页，不能访问本机、内网或保留地址")
        addresses.append(address)
    if not addresses:
        raise FetchError("unresolvable", "找不到这个网站，请检查链接")
    return str(addresses[0])


def fetch_page(
    url: str,
    *,
    resolver: Resolver = socket.getaddrinfo,
    transport: httpx2.BaseTransport | None = None,
    max_bytes: int = MAX_BYTES,
) -> Page:
    url = check_url(url)
    with httpx2.Client(timeout=TIMEOUT, transport=transport, follow_redirects=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            parts = urlsplit(url)
            host = parts.hostname or ""
            port = parts.port or (443 if parts.scheme == "https" else 80)
            address = public_address(host, port, resolver)
            literal = f"[{address}]" if ":" in address else address
            target = urlunsplit(parts._replace(netloc=f"{literal}:{port}"))
            headers = {
                "Host": parts.netloc,
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,text/plain,application/pdf;q=0.9,*/*;q=0.5",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
            }
            try:
                with client.stream(
                    "GET", target, headers=headers, extensions={"sni_hostname": host}
                ) as response:
                    if response.is_redirect:
                        location = response.headers.get("location", "")
                        url = check_url(urljoin(url, location))
                        continue
                    if response.status_code >= 400:
                        raise FetchError("http_error", _status_message(response.status_code))
                    media_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
                    declared = response.headers.get("content-length", "")
                    if declared.isdigit() and int(declared) > max_bytes:
                        raise FetchError("too_large", "网页内容过大，无法保存")
                    chunks: list[bytes] = []
                    size = 0
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > max_bytes:
                            raise FetchError("too_large", "网页内容过大，无法保存")
                        chunks.append(chunk)
                    return Page(url=url, media_type=media_type, content=b"".join(chunks))
            except httpx2.TimeoutException:
                raise FetchError("timeout", "网页长时间没有响应，请稍后重试") from None
            except httpx2.TransportError:
                raise FetchError("unreachable", "无法连接这个网站，请检查链接或稍后重试") from None
    raise FetchError("too_many_redirects", "网页跳转次数过多")


def _status_message(status: int) -> str:
    if status in (401, 403):
        return f"网站拒绝了访问（{status}），可能需要登录"
    if status in (404, 410):
        return f"网页不存在或已被删除（{status}）"
    if status == 429:
        return "网站限制了访问频率（429），请稍后重试"
    return f"网站返回了错误（{status}）"
