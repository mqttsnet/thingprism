"""Checking a proxy: which public address (and where) the outside world sees through it.

The check asks an IP information service (``ipinfo.io``-style JSON: ``ip``, ``city``, ``region``,
``country``) through the proxy. It runs on the server when an admin clicks 检测, and on the runner
before an environment's browser starts, because that is where the browser's traffic leaves.
"""

import time
from dataclasses import dataclass

import httpx2
from socksio.exceptions import SOCKSError

DEFAULT_CHECK_URL = "https://ipinfo.io/json"
TIMEOUT = 12.0


@dataclass(frozen=True, slots=True)
class ProxyCheckResult:
    ip: str | None
    location: str | None
    latency_ms: int | None
    error: str | None

    @property
    def ok(self) -> bool:
        return self.error is None


def _location(data: dict[str, object]) -> str | None:
    parts: list[str] = []
    for key in ("country", "region", "city"):
        value = data.get(key)
        if isinstance(value, str) and value.strip() and value.strip() not in parts:
            parts.append(value.strip())
    org = data.get("org")
    location = " · ".join(parts)
    if isinstance(org, str) and org.strip():
        location = f"{location}（{org.strip()[:60]}）" if location else org.strip()[:60]
    return location[:120] or None


def check(
    proxy_url: str | None,
    check_url: str = DEFAULT_CHECK_URL,
    *,
    transport: httpx2.BaseTransport | None = None,
    timeout: float = TIMEOUT,
) -> ProxyCheckResult:
    """The exit address through ``proxy_url`` (or directly, when it is None). Never raises."""
    started = time.monotonic()
    try:
        with httpx2.Client(
            proxy=proxy_url if transport is None else None,
            transport=transport,
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            response = client.get(check_url, headers={"Accept": "application/json"})
        latency = int((time.monotonic() - started) * 1000)
        if response.status_code == 407:
            return ProxyCheckResult(None, None, latency, "代理要求认证：用户名或密码不正确")
        if response.status_code >= 400:
            return ProxyCheckResult(None, None, latency, f"检测服务返回 {response.status_code}")
        data = response.json()
        if not isinstance(data, dict) or not isinstance(data.get("ip"), str):
            return ProxyCheckResult(None, None, latency, "检测服务的回复看不懂")
        return ProxyCheckResult(str(data["ip"])[:64], _location(data), latency, None)
    except httpx2.ProxyError as exc:
        return ProxyCheckResult(None, None, None, f"代理连接失败：{_reason(exc)}")
    except httpx2.TimeoutException:
        return ProxyCheckResult(None, None, None, "连接超时：代理没有响应")
    except httpx2.HTTPError as exc:
        return ProxyCheckResult(None, None, None, f"连接失败：{_reason(exc)}")
    except ValueError:
        return ProxyCheckResult(None, None, None, "检测服务的回复看不懂")
    except SOCKSError as exc:
        # A SOCKS handshake that goes wrong raises the SOCKS library's own errors, not httpx's.
        return ProxyCheckResult(None, None, None, f"代理连接失败：{_reason(exc)}")


# What the network libraries say (English, lower-cased fragments) and what to tell the admin. The
# first match wins, so the SOCKS "could not connect: Host unreachable" reply comes before the
# operating system's own "unreachable".
_REASONS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("invalid username/password", "407 "), "代理要求认证：用户名或密码不正确"),
    (("from proxy server, but got",), "代理的认证方式对不上：检查这个代理要不要用户名和密码"),
    (("proxy server could not connect",), "代理连不上外网"),
    (
        ("malformed reply", "not currently waiting"),
        "代理的回应和所选类型对不上，检查类型（HTTP、HTTPS、SOCKS5）是否选对",
    ),
    (
        (
            "name or service not known",
            "nodename nor servname",
            "name resolution",
            "getaddrinfo failed",
            "no address associated",
        ),
        "找不到这个主机，检查地址是否写对",
    ),
    (("connection refused",), "对方拒绝连接，检查端口是否正确、代理是否在运行"),
    (("network is unreachable", "no route to host", "host is unreachable"), "网络不通，连不到这个地址"),
    (("connection reset", "server disconnected", "unexpected eof", "remote end closed"), "连接被对方断开"),
    (("certificate verify failed",), "加密证书验证失败"),
)


def _reason(exc: Exception) -> str:
    text = _short(exc)
    lowered = text.lower()
    for fragments, reason in _REASONS:
        if any(fragment in lowered for fragment in fragments):
            return reason
    return text


def _short(exc: Exception) -> str:
    text = str(exc).strip() or type(exc).__name__
    return text[:160]
