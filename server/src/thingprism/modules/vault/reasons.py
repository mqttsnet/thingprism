"""Why a box cannot be fetched or kept."""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints
from thingprism.runner.keeping import MOVED_ON, NOT_ALLOWED

__all__ = ["reason"]

register_reasons(
    {
        NOT_ALLOWED: (
            "这台服务器没有开放同步，请联系它的管理员",
            "This server does not offer sync. Ask whoever runs it",
        ),
        MOVED_ON: ("另一台电脑刚刚更新过", "Another computer has just made a change"),
        "vault_full": (
            "一个人最多同步 {limit} 台电脑，先移除一台不用的",
            "One person can sync up to {limit} computers. Remove one you no longer use first",
        ),
        "vault_link_gone": (
            "这个链接过期了、用过了或者不对，请重新生成一个",
            "This link has expired, was used, or is wrong. Make a new one",
        ),
        "vault_number_taken": ("这个编号已经有电脑在用", "Another computer has this number already"),
        "vault_number_too_high": (
            "这次更新的编号高得不合理，没有收下",
            "The number of this change is unreasonably high, so it was not taken",
        ),
        "vault_not_last": (
            "还有别的电脑在同步，服务器上的内容留着",
            "Other computers still sync, so what is on the server stays",
        ),
    }
)
register_hints(
    {
        "vault_full": ("在「设置 → 同步」里移除一台", None),
        "vault_link_gone": ("重新生成一个链接，十分钟内有效", None),
    }
)
