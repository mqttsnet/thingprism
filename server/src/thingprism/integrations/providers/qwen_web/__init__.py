"""Qwen's chat site."""

from ..common.chat_site import chat_site

PROVIDER = chat_site(
    id="qwen_web",
    name="通义千问",
    vendor_id="alibaba",
    order=470,
    url="https://www.qianwen.com/",
    hosts=("qianwen.com", "tongyi.com", "tongyi.aliyun.com"),
    sign_in_hosts=("passport.aliyun.com", "login.taobao.com", "passport.taobao.com"),
)
