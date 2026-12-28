"""What can go wrong with exporting and importing, in words, and what helps."""

from collections.abc import Iterator
from contextlib import contextmanager

from thingprism.core.errors import AppError
from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints
from thingprism.integrations.bundle import BundleError

__all__ = ["reason", "said_plainly"]


@contextmanager
def said_plainly() -> Iterator[None]:
    """What is wrong with a file, as an answer to the request."""
    try:
        yield
    except BundleError as exc:
        raise AppError.because(exc.reason) from None


register_reasons(
    {
        "transfer_secret_unreadable": "「{name}」保存的密钥打不开（服务密钥可能换过），请重新填写后再导出",
        "move_not_your_computer": "「{name}」登录在别人的电脑上，只有电脑的主人能搬",
        "transfer_seat": "「{name}」是团队给的席位，不能带走，到新电脑上重新登录一次",
        "transfer_nothing_chosen": "先选至少一个要导入的账号",
        "transfer_here_already": "这里已经有了",
        "move_nothing": "这里没有能一起搬的登录，可以不带登录导出，到那边登录一次",
        "move_going_on": "「{name}」的登录已经在搬了，先处理上一次",
        "move_not_ready": "这次搬家已经结束，或者还没有准备好",
        "move_still_usable": "文件在 {date} 之前都能用，过了那天才能放回来，免得两台电脑同时登录",
        "moving_back": "等原来的电脑连上，就把登录放回去",
        "moving_away": "登录已经收好，等着搬去另一台电脑",
        "signed_in_elsewhere": "登录在 {date} 搬去了另一台电脑",
        "sign_in_used": "这份文件里的登录已经在这里用过一次，一份登录只能搬到一台电脑",
        "sign_in_arriving": "正在放好搬来的登录",
        "transfer_proxy_local": "它用的是原来那台电脑上的代理软件，这里要有同样的代理才能用",
    }
)
register_hints(
    {
        "transfer_secret_unreadable": ("在这个账号里重新填写，再导出一次", None),
        "transfer_proxy_local": ("换一个这里已经有的代理", "change_proxy"),
        "moving_away": ("在通知里保存文件，或者选不搬了", None),
        "signed_in_elsewhere": ("要在这台电脑上用，就重新登录一次", "relogin"),
        "sign_in_used": ("在这台电脑上重新登录一次", "relogin"),
        "transfer_seat": ("先取消勾选它，再导出其他账号", None),
    }
)
