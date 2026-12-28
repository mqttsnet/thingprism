"""Any other service with a compatible interface, for example a relay. Address and key are the user's."""

from dataclasses import replace

from ..common.api_vendor import api_vendor
from .gateway import GATEWAY, CustomOptions

PROVIDER = replace(
    api_vendor(
        id="custom",
        name="自定义",
        vendor_id="custom",
        order=330,
        needs_base_url=True,
        gateway=GATEWAY,
    ),
    options_model=CustomOptions,
)
