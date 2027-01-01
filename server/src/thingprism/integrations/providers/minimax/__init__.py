"""The MiniMax API."""

from ..common.api_vendor import api_vendor
from .balance import MiniMaxPlan
from .gateway import GATEWAY

PROVIDER = api_vendor(
    id="minimax",
    name="MiniMax",
    vendor_id="minimax",
    order=300,
    hosts=("api.minimax.cn",),
    gateway=GATEWAY,
    balance=MiniMaxPlan(),
)
