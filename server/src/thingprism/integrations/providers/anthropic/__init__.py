"""The Anthropic API."""

from ..common.api_vendor import api_vendor
from .gateway import GATEWAY

PROVIDER = api_vendor(
    id="anthropic",
    name="Anthropic API",
    vendor_id="anthropic",
    order=210,
    hosts=("api.anthropic.com",),
    gateway=GATEWAY,
)
