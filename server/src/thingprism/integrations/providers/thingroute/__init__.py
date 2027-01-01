"""ThingRoute: multi-model AI gateway speaking both OpenAI and Anthropic protocols."""

from dataclasses import replace

from ..common.api_vendor import api_vendor
from .balance import ThingRouteBalance
from .gateway import GATEWAY, ThingRouteOptions

PROVIDER = replace(
    api_vendor(
        id="thingroute",
        name="ThingRoute",
        vendor_id="thingroute",
        order=255,
        hosts=("thingroute.com",),
        gateway=GATEWAY,
        balance=ThingRouteBalance(),
    ),
    options_model=ThingRouteOptions,
)
