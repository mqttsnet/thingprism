"""IPinfo.CV: score and a comparison of a dozen databases."""

from .base import PageOnly

SOURCE = PageOnly(
    id="ipinfo_cv",
    name="IPinfo.CV",
    description="评分、类型、十几个来源对比",
    page="https://ipinfo.cv/ip/{ip}",
)
