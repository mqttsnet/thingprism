"""The xAI API (Grok)."""

from ..common.api_vendor import api_vendor
from .gateway import GATEWAY

PROVIDER = api_vendor(
    id="xai",
    name="xAI API",
    vendor_id="xai",
    order=230,
    hosts=("api.x.ai",),
    gateway=GATEWAY,
)
