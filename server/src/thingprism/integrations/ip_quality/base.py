"""One shape for what the IP quality websites say. A higher score is always the cleaner address."""

from dataclasses import dataclass
from typing import Literal, Protocol
from urllib.parse import quote

import httpx2

IpType = Literal["datacenter", "residential", "mobile", "business"]
USER_AGENT = "ThingPrism"
TIMEOUT = 12.0


@dataclass(frozen=True, slots=True, kw_only=True)
class Quality:
    """``None`` everywhere means: this site does not say. It is never a "no" or a zero."""

    score: int | None = None
    """0 to 100, 100 is the cleanest."""
    type: IpType | None = None
    native: bool | None = None
    """Registered in the country it is used in."""
    human_percent: int | None = None
    """Share of people, not programs, in the traffic of its network."""
    vpn: bool | None = None
    open_proxy: bool | None = None
    tor: bool | None = None
    abuse: bool | None = None


QualityErrorCode = Literal[
    "quality_no_api",  # the site publishes no interface: only its page can be opened
    "quality_limit",  # no more questions today
    "quality_unavailable",
    "quality_changed",  # the answer no longer has the known shape
]


class QualityError(Exception):
    """No answer. ``text`` is Chinese; earlier results stay valid."""

    def __init__(self, code: QualityErrorCode, text: str) -> None:
        super().__init__(text)
        self.code: QualityErrorCode = code
        self.text = text


class QualitySource(Protocol):
    @property
    def id(self) -> str: ...

    @property
    def name(self) -> str: ...

    @property
    def description(self) -> str:
        """What it can tell, in a few Chinese words."""
        ...

    @property
    def page(self) -> str:
        """The page a person opens, with ``{ip}`` where the address goes."""
        ...

    @property
    def automatic(self) -> bool:
        """Whether programs may ask it."""
        ...

    def look_up(self, ip: str, *, transport: httpx2.BaseTransport | None = None) -> Quality:
        """Ask about one address and send nothing else. Raises ``QualityError``."""
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class PageOnly:
    """A site without a public interface for scores. Its rules (robots.txt) keep programs away from
    ``/api/``, so until its owner agrees the user opens the page and nothing is asked in between."""

    id: str
    name: str
    description: str
    page: str
    automatic: bool = False

    def look_up(self, ip: str, *, transport: httpx2.BaseTransport | None = None) -> Quality:
        raise QualityError("quality_no_api", f"{self.name} 没有公开的查询接口，请打开网页查看")


def page_url(source: QualitySource, ip: str) -> str:
    return source.page.replace("{ip}", quote(ip, safe=""))
