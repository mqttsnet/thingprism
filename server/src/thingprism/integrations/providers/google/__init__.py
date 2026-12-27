"""The Gemini API of Google AI Studio."""

from ..common.api_vendor import api_vendor
from .gateway import GATEWAY

PROVIDER = api_vendor(
    id="google",
    name="Gemini API",
    vendor_id="google",
    order=220,
    hosts=("generativelanguage.googleapis.com",),
    gateway=GATEWAY,
)
