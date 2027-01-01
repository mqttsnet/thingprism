"""Asking a service what is left of an API key. How each one does it is in its provider's folder."""

from collections.abc import Callable
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import httpx2

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason
from thingprism.integrations.providers.base import Balance, QuotaReading
from thingprism.integrations.proxies import ProxyEndpoint
from thingprism.integrations.web.addresses import AddressRule

SOURCE = "balance"
TIMEOUT = 12.0
MAX_ANSWER = 256 * 1024

register_reasons(
    {
        "balance_refused": "这家服务没有让这个 Key 查余额",
        "balance_busy": "这家服务说查得太勤了，过一会儿再查",
        "balance_not_reached": "没有连上这家服务，余额没有更新",
        "balance_unreadable": "这家服务返回的余额看不懂，可能是接口变了",
    }
)


class _Unknown(Exception):
    def __init__(self, why: Reason) -> None:
        super().__init__(why.code)
        self.reason = why


def host_of(balance: Balance | None, base_url: str | None) -> str | None:
    """Where an account is asked. ``None``: nowhere, because its address is not the vendor's own."""
    if balance is None:
        return None
    if not base_url:
        return balance.hosts[0]
    parts = urlsplit(base_url)
    return (
        parts.hostname
        if parts.scheme == "https" and parts.port is None and parts.hostname in balance.hosts
        else None
    )


def read(
    balance: Balance,
    host: str,
    key: str,
    proxy: ProxyEndpoint | None,
    now: datetime,
    *,
    addresses: AddressRule | None = None,
    transport: httpx2.BaseTransport | None = None,
) -> QuotaReading:
    """Never raises: what goes wrong is a reading with the reason, and the numbers before stay."""
    client = (
        httpx2.Client(transport=transport)
        if transport is not None
        else (addresses or AddressRule()).client(proxy=proxy.url if proxy else None, timeout=TIMEOUT)
    )
    try:
        with client:
            return balance.read(host, _asker(client, host, key), now)
    except _Unknown as exc:
        why = exc.reason
    except (KeyError, TypeError, ValueError, IndexError, StopIteration, OverflowError, ArithmeticError):
        why = reason("balance_unreadable")
    except Exception:  # connections fail in many ways
        why = reason("balance_not_reached")
    return QuotaReading(source=SOURCE, observed_at=now, error=why)


def _asker(client: httpx2.Client, host: str, key: str) -> Callable[..., dict[str, Any]]:
    def ask(path: str, *, signed: bool = True) -> dict[str, Any]:
        headers = {"Accept": "application/json"} | ({"Authorization": f"Bearer {key}"} if signed else {})
        response = client.get(f"https://{host}{path}", headers=headers, follow_redirects=False)
        if response.status_code in (401, 403):
            raise _Unknown(reason("balance_refused"))
        if response.status_code == 429:
            raise _Unknown(reason("balance_busy"))
        if response.status_code >= 500:
            raise _Unknown(reason("balance_not_reached"))
        if response.status_code != 200 or len(response.content) > MAX_ANSWER:
            raise _Unknown(reason("balance_unreadable"))
        found = response.json()
        if not isinstance(found, dict):
            raise ValueError("no object")
        return found

    return ask
