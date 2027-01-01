"""Vendors that are an address and an API key: no program, no sign-in, nothing on the computer.

Their folder holds the facts (name, hosts, and in ``gateway.py`` how the vendor's interface differs
from the usual ones). Accounts of these vendors serve the gateway only.
"""

from typing import TYPE_CHECKING

from ..base import Balance, Descriptor, LoginMethod, Provider, ProviderKind, Use

if TYPE_CHECKING:
    from thingprism.integrations.llm.upstream import Upstream


def api_vendor(
    *,
    id: str,
    name: str,
    vendor_id: str,
    order: int,
    hosts: tuple[str, ...] = (),
    icon: str = "",
    needs_base_url: bool = False,
    gateway: "Upstream | None" = None,
    balance: Balance | None = None,
) -> Provider:
    return Provider(
        descriptor=Descriptor(
            id=id,
            name=name,
            vendor_id=vendor_id,
            kind=ProviderKind.API,
            use=Use.GATEWAY,
            icon=icon,
            login_methods=(LoginMethod.API_KEY,),
            needs_base_url=needs_base_url,
            order=order,
        ),
        hosts=hosts,
        gateway=gateway,
        balance=balance,
    )
