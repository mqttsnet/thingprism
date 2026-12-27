"""The MiniMax API."""

from ..common.api_vendor import api_vendor
from .gateway import GATEWAY

PROVIDER = api_vendor(
    id="minimax",
    name="MiniMax",
    vendor_id="minimax",
    order=300,
    hosts=("api.minimaxi.com",),
    gateway=GATEWAY,
)
