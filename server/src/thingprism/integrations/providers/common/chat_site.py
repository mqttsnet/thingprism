"""Vendors' chat sites: an address and the hosts that belong to it. No code per site."""

from collections.abc import Callable
from datetime import datetime

from ..base import Descriptor, LoginMethod, Provider, ProviderKind, QuotaReading, Use, WebPage

GOOGLE = ("accounts.google.com", "accounts.youtube.com")
APPLE = ("appleid.apple.com", "idmsa.apple.com")
MICROSOFT = ("login.microsoftonline.com", "login.live.com", "login.microsoft.com")
"""Sign-in services many sites offer. A site gets only those it really uses."""


def chat_site(
    *,
    id: str,
    name: str,
    vendor_id: str,
    order: int,
    url: str,
    hosts: tuple[str, ...],
    sign_in_hosts: tuple[str, ...] = (),
    signed_out: tuple[str, ...] = (),
    quota_near: str = "",
    parse_quota: Callable[[list[str], datetime], QuotaReading | None] | None = None,
) -> Provider:
    return Provider(
        descriptor=Descriptor(
            id=id,
            name=name,
            vendor_id=vendor_id,
            kind=ProviderKind.WEB,
            use=Use.CHAT,
            login_methods=(LoginMethod.WINDOW,),
            order=order,
        ),
        web=WebPage(
            url=url,
            hosts=hosts,
            sign_in_hosts=sign_in_hosts,
            signed_out=signed_out,
            quota_near=quota_near,
            parse_quota=parse_quota,
        ),
        hosts=(hosts[0],),
    )
