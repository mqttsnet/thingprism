"""OpenRouter: many vendors behind one key."""

from ..common.api_vendor import api_vendor
from .balance import OpenRouterBalance
from .gateway import GATEWAY

PROVIDER = api_vendor(
    id="openrouter",
    name="OpenRouter",
    vendor_id="openrouter",
    order=250,
    hosts=("openrouter.ai",),
    gateway=GATEWAY,
    balance=OpenRouterBalance(),
)
