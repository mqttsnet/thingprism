"""Qwen, through Alibaba Cloud Model Studio."""

from ..common.api_vendor import api_vendor
from .gateway import GATEWAY

PROVIDER = api_vendor(
    id="qwen",
    name="通义千问",
    vendor_id="alibaba",
    order=260,
    hosts=("dashscope.aliyuncs.com",),
    gateway=GATEWAY,
)
