"""proxycheck.io, version 3 of its interface. It needs no key for 100 addresses a day.

Its risk goes from 0 (clean) to 100, so it is turned around here.
"""

from typing import Any
from urllib.parse import quote

import httpx2

from .base import TIMEOUT, USER_AGENT, IpType, Quality, QualityError

URL = "https://proxycheck.io/v3/"
_TYPES: dict[str, IpType] = {
    "hosting": "datacenter",
    "residential": "residential",
    "wireless": "mobile",
    "business": "business",
}


class ProxyCheck:
    id = "proxycheck"
    name = "proxycheck.io"
    description = "风险分、代理和 VPN 识别"
    page = "https://proxycheck.io/threats/{ip}"
    automatic = True

    def look_up(self, ip: str, *, transport: httpx2.BaseTransport | None = None) -> Quality:
        try:
            with httpx2.Client(transport=transport, timeout=TIMEOUT, trust_env=False) as client:
                response = client.get(URL + quote(ip, safe=""), headers={"User-Agent": USER_AGENT})
        except httpx2.HTTPError:
            raise QualityError("quality_unavailable", f"暂时连不上 {self.name}") from None
        try:
            data = response.json()
        except ValueError:
            data = None
        if response.status_code in (401, 403, 429) or (
            isinstance(data, dict) and data.get("status") == "denied"
        ):
            raise QualityError("quality_limit", f"{self.name} 今天的免费查询次数用完了，明天再查")
        if response.status_code >= 400:
            raise QualityError("quality_unavailable", f"{self.name} 返回 {response.status_code}")
        return self.read(data, ip)

    def read(self, data: Any, ip: str) -> Quality:
        found = data.get(ip) if isinstance(data, dict) else None
        network = found.get("network") if isinstance(found, dict) else None
        marks = found.get("detections") if isinstance(found, dict) else None
        if not isinstance(marks, dict):
            raise QualityError("quality_changed", f"{self.name} 的回复格式变了，暂时读不出来")
        kind = network.get("type") if isinstance(network, dict) else None
        return Quality(
            score=_cleanness(marks.get("risk")),
            type=_TYPES.get(kind.lower()) if isinstance(kind, str) else None,
            vpn=_flag(marks, "vpn"),
            open_proxy=_flag(marks, "proxy"),
            tor=_flag(marks, "tor"),
            abuse=_any(_flag(marks, "compromised"), _flag(marks, "scraper")),
        )


def _cleanness(risk: Any) -> int | None:
    if isinstance(risk, int) and not isinstance(risk, bool) and 0 <= risk <= 100:
        return 100 - risk
    return None


def _flag(marks: dict[str, Any], name: str) -> bool | None:
    value = marks.get(name)
    return value if isinstance(value, bool) else None


def _any(*flags: bool | None) -> bool | None:
    """Yes when one says yes, unknown when none says anything."""
    known = [flag for flag in flags if flag is not None]
    return any(known) if known else None


SOURCE = ProxyCheck()
