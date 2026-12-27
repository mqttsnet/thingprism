"""The Mistral API."""

from ..common.api_vendor import api_vendor
from .gateway import GATEWAY

PROVIDER = api_vendor(
    id="mistral",
    name="Mistral",
    vendor_id="mistral",
    order=310,
    hosts=("api.mistral.ai",),
    gateway=GATEWAY,
)
