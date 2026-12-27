"""GLM, by Zhipu."""

from ..common.api_vendor import api_vendor
from .gateway import GATEWAY

PROVIDER = api_vendor(
    id="zhipu",
    name="智谱 GLM",
    vendor_id="zhipu",
    order=280,
    hosts=("open.bigmodel.cn",),
    gateway=GATEWAY,
)
