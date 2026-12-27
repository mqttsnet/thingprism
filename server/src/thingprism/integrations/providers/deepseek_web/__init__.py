"""DeepSeek's chat site."""

from ..common.chat_site import APPLE, GOOGLE, chat_site

PROVIDER = chat_site(
    id="deepseek_web",
    name="DeepSeek",
    vendor_id="deepseek",
    order=500,
    url="https://chat.deepseek.com/",
    hosts=("chat.deepseek.com",),
    sign_in_hosts=("open.weixin.qq.com", *GOOGLE, *APPLE),
    signed_out=("chat.deepseek.com/sign_in*",),
)
