"""Doubao, through Volcano Ark."""

from ..common.api_vendor import api_vendor
from .gateway import GATEWAY

PROVIDER = api_vendor(
    id="doubao",
    name="豆包",
    vendor_id="bytedance",
    order=290,
    hosts=("ark.cn-beijing.volces.com",),
    gateway=GATEWAY,
)
