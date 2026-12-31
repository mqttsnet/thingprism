"""Yuanbao, Tencent's chat site."""

from ..common.chat_site import chat_site

PROVIDER = chat_site(
    id="yuanbao",
    name="腾讯元宝",
    vendor_id="tencent",
    order=480,
    url="https://yuanbao.tencent.com/chat",
    hosts=("yuanbao.tencent.com",),
    sign_in_hosts=("open.weixin.qq.com", "graph.qq.com", "xui.ptlogin2.qq.com"),
)
