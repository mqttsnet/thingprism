"""How clean an exit address is, according to websites that rate addresses.

One module per site, one common result (``Quality``). The sites disagree by dozens of points on the
same address, so a result always travels with the name of its source. Only the address is sent.

A new site is a new module with a ``SOURCE`` and a line in ``SOURCES``.
"""

from . import coffee, ipinfo_cv, proxycheck
from .base import IpType, Quality, QualityError, QualitySource, page_url

DEFAULT = coffee.SOURCE.id
SOURCES: dict[str, QualitySource] = {
    source.id: source for source in (coffee.SOURCE, ipinfo_cv.SOURCE, proxycheck.SOURCE)
}
"""In the order they are offered."""


def answering(source_id: str) -> QualitySource | None:
    """The source to ask when ``source_id`` is chosen: itself when programs may ask it, else the first
    one that answers programs. Its result carries its own name, not the chosen one's."""
    chosen = SOURCES.get(source_id)
    if chosen is not None and chosen.automatic:
        return chosen
    return next((source for source in SOURCES.values() if source.automatic), None)


__all__ = [
    "DEFAULT",
    "SOURCES",
    "IpType",
    "Quality",
    "QualityError",
    "QualitySource",
    "answering",
    "page_url",
]
