"""Ollama: models on the user's own computer. The address is the user's, a key is optional."""

from ..common.api_vendor import api_vendor
from .gateway import GATEWAY

PROVIDER = api_vendor(
    id="ollama",
    name="Ollama",
    vendor_id="ollama",
    order=320,
    needs_base_url=True,
    gateway=GATEWAY,
)
