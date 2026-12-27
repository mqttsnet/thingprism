"""Post a small message to an address a user has given, under the rule for such addresses.

The internet needs https. Redirects are not followed, since the address itself is usually the password.
"""

import ipaddress
from typing import Any
from urllib.parse import urlsplit

import httpx2

from .addresses import OWN, AddressRefused, AddressRule

TIMEOUT = httpx2.Timeout(10.0)
MAX_ANSWER = 64 * 1024
USER_AGENT = "ThingPrism"


class NotSent(Exception):
    """``code`` is a registered reason or one of ``bad_address``, ``not_secure``, ``timeout`` and
    ``unreachable``. It names no address."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def post_json(
    url: str,
    body: dict[str, Any],
    *,
    rule: AddressRule,
    headers: dict[str, str] | None = None,
    transport: httpx2.BaseTransport | None = None,
) -> tuple[int, bytes]:
    """The status and the beginning of the answer. Raises ``NotSent``. ``transport``: for tests; the
    rule is asked all the same."""
    parts, port = _split(url)
    try:
        found = rule.addresses(parts.hostname or "", port)
        inside = all(any(ipaddress.ip_address(a) in network for network in OWN) for a in found)
        if parts.scheme != "https" and not inside:
            raise NotSent("not_secure")
        sent = {"User-Agent": USER_AGENT, **(headers or {})}
        client = httpx2.Client(transport=transport) if transport is not None else rule.client(timeout=TIMEOUT)
        with client, client.stream("POST", url, json=body, headers=sent) as response:
            answer = b""
            for chunk in response.iter_bytes():
                answer += chunk
                if len(answer) >= MAX_ANSWER:
                    break
            return response.status_code, answer[:MAX_ANSWER]
    except AddressRefused as exc:
        raise NotSent(exc.code) from None
    except httpx2.TimeoutException:
        raise NotSent("timeout") from None
    except httpx2.TransportError:
        raise NotSent("unreachable") from None


def _split(url: str) -> tuple[Any, int]:
    try:
        parts = urlsplit(url.strip())
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        raise NotSent("bad_address") from None
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None:
        raise NotSent("bad_address")
    return parts, port
