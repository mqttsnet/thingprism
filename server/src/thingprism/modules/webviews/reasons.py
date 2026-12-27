"""Why an official page cannot be shown, and what helps."""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints

__all__ = ["reason"]

register_reasons(
    {
        "page_none": "这个账号没有可以打开的官网页面",
        "page_private": "这个页面是别人登录的，只有本人能打开",
        "page_not_open": "这个页面没有打开",
        "page_not_opened": "页面没有打开，请再试一次",
    }
)
register_hints({"page_not_opened": ("再试一次；还不行就导出日志", "export_logs")})
