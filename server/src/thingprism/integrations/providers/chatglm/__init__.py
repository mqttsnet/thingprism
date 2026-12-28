"""ChatGLM, Zhipu's chat site."""

from ..common.chat_site import chat_site

PROVIDER = chat_site(
    id="chatglm",
    name="智谱清言",
    vendor_id="zhipu",
    order=510,
    url="https://chatglm.cn/",
    hosts=("chatglm.cn",),
    sign_in_hosts=("open.weixin.qq.com",),
)
