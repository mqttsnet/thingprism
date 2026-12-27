"""Why a page of an account could not be opened on this computer, and what helps."""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints

__all__ = ["reason"]

register_reasons(
    {
        "browser_missing": "这台电脑上没有找到 Chrome 或 Edge",
        "browser_named_missing": "这台电脑上没有找到 {browser}",
        "browser_not_started": "浏览器没有打开，请再试一次",
        "browser_unknown": "确认不了这个账号上次的窗口关了没有，所以没有打开",
        "relay_owner_unknown": "这个系统分不清是谁在用代理，为了不让其他程序借用，没有打开",
        "environment_not_open": "这个账号的窗口没有开着",
        "environment_ended": "ThingPrism 停止了，这个窗口也一起关了",
        "check_not_here": "这台电脑上还不能检查环境",
        "check_failed": "检查没有做完，请再试一次",
        "sign_in_window_closed": "登录窗口关掉了，还没有登录完",
    }
)
register_hints(
    {
        "browser_missing": ("安装 Chrome 或 Edge 之后再试", None),
        "browser_named_missing": ("换一个浏览器，或者用内置窗口登录", None),
        "browser_not_started": ("再试一次；还不行就导出日志", "export_logs"),
        "browser_unknown": ("关掉这个账号的窗口，再试一次", None),
        "check_failed": ("再试一次；一直这样就检查这个账号的代理", "change_proxy"),
        "sign_in_window_closed": ("重新开始登录", "relogin"),
    }
)
