"""Doubao's chat site."""

from ..common.chat_site import chat_site

PROVIDER = chat_site(
    id="doubao_web",
    name="豆包",
    vendor_id="bytedance",
    order=460,
    url="https://www.doubao.com/chat/",
    hosts=("doubao.com",),
    sign_in_hosts=("open.douyin.com", "sso.douyin.com"),
)
