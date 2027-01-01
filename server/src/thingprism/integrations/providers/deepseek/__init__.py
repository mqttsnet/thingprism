"""The DeepSeek API."""

from ..common.api_vendor import api_vendor
from .balance import DeepSeekBalance
from .gateway import GATEWAY

PROVIDER = api_vendor(
    id="deepseek",
    name="DeepSeek",
    vendor_id="deepseek",
    order=240,
    hosts=("api.deepseek.com",),
    gateway=GATEWAY,
    balance=DeepSeekBalance(),
)
