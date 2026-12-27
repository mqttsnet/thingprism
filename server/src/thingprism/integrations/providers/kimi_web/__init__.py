"""Kimi's chat site."""

from ..common.chat_site import GOOGLE, chat_site

PROVIDER = chat_site(
    id="kimi_web",
    name="Kimi",
    vendor_id="moonshot",
    order=490,
    url="https://www.kimi.com/",
    hosts=("kimi.com", "kimi.moonshot.cn"),
    sign_in_hosts=("open.weixin.qq.com", *GOOGLE),
)
