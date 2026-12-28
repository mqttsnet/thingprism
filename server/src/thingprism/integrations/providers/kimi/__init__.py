"""Kimi, by Moonshot AI."""

from ..common.api_vendor import api_vendor
from .gateway import GATEWAY

PROVIDER = api_vendor(
    id="kimi",
    name="Kimi",
    vendor_id="moonshot",
    order=270,
    hosts=("api.moonshot.cn",),
    gateway=GATEWAY,
)
