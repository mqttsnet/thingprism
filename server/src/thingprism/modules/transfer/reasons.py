"""What can go wrong with exporting and importing, in words, and what helps."""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints

__all__ = ["reason"]

register_reasons(
    {
        "transfer_secret_unreadable": "「{name}」保存的密钥打不开（服务密钥可能换过），请重新填写后再导出",
        "transfer_not_yours": "「{name}」登录在别人的电脑上，只有本人能导出",
        "transfer_nothing_chosen": "先选至少一个要导入的账号",
        "transfer_here_already": "这里已经有了",
        "transfer_proxy_local": "它用的是原来那台电脑上的代理软件，这里要有同样的代理才能用",
    }
)
register_hints(
    {
        "transfer_secret_unreadable": ("在这个账号里重新填写，再导出一次", None),
        "transfer_proxy_local": ("换一个这里已经有的代理", "change_proxy"),
        "transfer_not_yours": ("先取消勾选它，或者请对方自己导出", None),
    }
)
