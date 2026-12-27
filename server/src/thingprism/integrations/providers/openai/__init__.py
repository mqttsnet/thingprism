"""The OpenAI API."""

from ..common.api_vendor import api_vendor
from .gateway import GATEWAY

PROVIDER = api_vendor(
    id="openai",
    name="OpenAI API",
    vendor_id="openai",
    order=200,
    hosts=("api.openai.com",),
    gateway=GATEWAY,
)
