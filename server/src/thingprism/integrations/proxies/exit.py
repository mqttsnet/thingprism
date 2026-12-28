"""Which public address the outside world sees through a proxy, and where that is.

One question to an IP information service (``ipinfo.io``-style JSON: ``ip``, ``city``, ``region``,
``country``, ``org``, ``timezone``), asked through a relay so that the check takes exactly the way
the tools will take. Nothing about the user or the account is sent.
"""

import ipaddress
import json
import re
from dataclasses import dataclass
from typing import Any

import httpx2

from .countries import language_of, zone_of
from .endpoint import ProxyEndpoint, ProxyError
from .relay import Relay

DEFAULT_CHECK_URL = "https://ipinfo.io/json"
TIMEOUT = 12.0
LONGEST = 256 * 1024

_ASN = re.compile(r"^AS\d+\s+")


@dataclass(frozen=True, slots=True)
class ExitInfo:
    ip: str
    country: str | None
    """ISO 3166 code in capitals, such as ``US``."""
    city: str | None
    isp: str | None
    timezone: str | None
    """IANA name, such as ``America/New_York``."""
    locale: str | None
    """BCP 47 tag derived from the country, such as ``en-US``."""


class ExitServiceError(Exception):
    """The proxy works, but the information service did not answer usefully. The exit is unknown,
    which says nothing about the proxy. ``text`` is Chinese."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.text = text


def find_exit(
    endpoint: ProxyEndpoint, check_url: str = DEFAULT_CHECK_URL, *, timeout: float = TIMEOUT
) -> ExitInfo:
    """The exit of the proxy. Raises ``ProxyError`` or ``ExitServiceError``."""
    # The address of the service comes from the server's settings, so a local one is allowed.
    with Relay(endpoint, allow_local=True, connect_timeout=timeout) as relay:
        try:
            with (
                httpx2.Client(
                    proxy=relay.url, timeout=timeout, follow_redirects=False, trust_env=False
                ) as client,
                client.stream("GET", check_url, headers={"Accept": "application/json"}) as response,
            ):
                status, raw = response.status_code, bytearray()
                for piece in response.iter_bytes():
                    raw += piece
                    if len(raw) > LONGEST:  # it comes through the proxy, which may be anybody's
                        break
        except httpx2.TimeoutException:
            raise relay.last_error or ProxyError("target_unreachable", "经过代理访问外网超时") from None
        except httpx2.HTTPError:
            raise relay.last_error or ProxyError("target_unreachable", "经过代理连不上外网") from None
        if relay.last_error is not None:  # a plain HTTP request gets the relay's own 502
            raise relay.last_error
    if status >= 400:
        raise ExitServiceError(f"查询出口的网站返回 {status}")
    try:
        return read_exit(json.loads(bytes(raw)))
    except (ValueError, RecursionError):
        raise ExitServiceError("查询出口的网站的回复看不懂") from None


def read_exit(data: Any) -> ExitInfo:
    """The service's answer in our terms. Raises ``ValueError`` when there is no address in it."""
    if not isinstance(data, dict) or not (ip := _text(data.get("ip"), 64)):
        raise ValueError("no address in the answer")
    ip = str(ipaddress.ip_address(ip))
    given = (_text(data.get("country"), 2) or "").upper()
    country = given if re.fullmatch(r"[A-Z]{2}", given) else None
    organisation = _text(data.get("org"), 120)
    return ExitInfo(
        ip=ip,
        country=country,
        city=_text(data.get("city"), 80),
        isp=_ASN.sub("", organisation) if organisation else None,
        timezone=zone_of(country, _text(data.get("timezone"), 64)),
        locale=language_of(country),
    )


def _text(value: Any, limit: int) -> str | None:
    """Without anything invisible: PostgreSQL takes no zero byte, and no page shows one."""
    if not isinstance(value, str):
        return None
    return "".join(c for c in value[: limit * 4] if c.isprintable()).strip()[:limit] or None
