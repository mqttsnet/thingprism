"""Net.Coffee: score, type of address, share of human traffic, risk marks. The default choice."""

from .base import PageOnly

SOURCE = PageOnly(
    id="coffee",
    name="Net.Coffee",
    description="评分、住宅或机房、真人流量",
    page="https://ip.net.coffee/ip/{ip}",
)
