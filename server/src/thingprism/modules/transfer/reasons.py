"""What can go wrong with exporting and importing, in words, and what helps."""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints

__all__ = ["reason"]

register_reasons(
    {
        "transfer_secret_unreadable": "「{name}」保存的密钥打不开（服务密钥可能换过），请重新填写后再导出",
        "transfer_seat": "「{name}」是团队给的席位，不能带走，到新电脑上重新登录一次",
        "transfer_nothing_chosen": "先选至少一个要导入的账号",
        "transfer_here_already": "这里已经有了",
        "transfer_proxy_local": "它用的是原来那台电脑上的代理软件，这里要有同样的代理才能用",
    }
)
register_hints(
    {
        "transfer_secret_unreadable": ("在这个账号里重新填写，再导出一次", None),
        "transfer_proxy_local": ("换一个这里已经有的代理", "change_proxy"),
        "transfer_seat": ("先取消勾选它，再导出其他账号", None),
    }
)
