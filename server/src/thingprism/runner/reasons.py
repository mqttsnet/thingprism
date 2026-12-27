"""What can go wrong with windows and terminals on this computer, in words, and what helps."""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints
from thingprism.integrations.providers import reasons as _shared  # noqa: F401 - registers the tools' own

__all__ = ["reason"]

register_reasons(
    {
        "tool_path_missing": "这个位置没有文件",
        "tool_path_invalid": "这个位置的程序不是 {tool}",
        "tool_ended_early": "程序一打开就退出了（退出码 {exit_code}），原因在它的窗口里",
        "tool_unknown": "这个版本的 ThingPrism 不认识这个工具，请先更新",
        "mode_not_supported": "{tool} 不能用这种方式打开",
        "no_terminal": "这台电脑上没有找到能用的终端",
        "terminal_not_opened": "终端没有打开，请换一个终端再试",
        "terminal_not_allowed": "系统不允许 ThingPrism 控制这个终端",
        "window_not_shown": "一直没有出现窗口，请看看终端或系统有没有在等你确认",
        "window_not_found": "找不到这个窗口，它可能已经关了",
        "window_already_open": "这个窗口已经开着",
        "window_unknown": "确认不了这个窗口还在不在，所以没有动它",
        "window_not_closed": "窗口没有关掉，请自己关一下再试",
        "window_closed": "窗口关了",
        "window_failed": "程序出错退出了（退出码 {exit_code}）",
        "window_busy": "这个窗口正在处理上一个操作，请稍等",
        "working_dir_missing": "工作目录不在了或打不开，请换个文件夹",
        "command_unreadable": "这台电脑读不懂这个操作，两边的版本可能不一样",
        "computer_error": "这台电脑上出了意外错误，请看日志",
        "sign_in_queued": "另一个登录正在进行，等它结束就轮到你",
        "sign_in_not_offered": "{tool} 不支持这种登录方式",
        "account_in_use": "这个账号的窗口还开着，请先关掉",
        "window_not_raised": "没能切到这个窗口，请自己点一下它",
        "args_unreadable": "启动参数里的引号没有成对",
        "relay_not_started": "代理没有准备好，请再试一次",
        "relay_ended": "这个窗口的代理中断了，请重开窗口",
        "sign_in_missing": "这个账号还没有登录",
        "wrong_account": "现在登录的是 {found}，不是这个窗口绑定的 {wanted}",
        "original_in_use": "「{name}」正在用原来的那份，两个窗口不能同时打开它",
        "close_for_sign_in": "这个空间第一次打开要登录。请先退出其他 {tool} 窗口，退出后会自动继续",
        "sign_in_going_on": "「{name}」正在登录，登录好之前先别打开别的 {tool} 窗口",
        "sign_in_in_window": "请在打开的窗口里登录这个账号",
        "others_not_closed": "其他 {tool} 窗口一直没有退出，所以没有打开",
        "tool_store_only": "这台电脑上的 {tool} 是微软商店版，多开还没有实测过，请先用命令行",
        "original_open": "{tool} 正开着，请先退出它再用原来的那份打开",
        "share_differs": "这个账号的另一个窗口正开着，共用设置不一样，请先关掉它",
        "conversation_open": "这个对话在另一个窗口里开着，同时写会丢消息",
        "conversation_not_shared": "这两个账号没有共用历史，接不上之前的对话",
        "conversation_unknown": "还不知道当前是哪个对话，接不上",
        "step_not_finished": "当前这一步一直没有做完，所以没有换",
        "switch_undone": "新账号没有打开，已经用原来的账号重新打开",
        "switch_lost": "新账号没有打开，原来的窗口也没能重新打开",
    }
)
register_hints(
    {
        "tool_path_missing": ("重新选择程序的位置", "locate_tool"),
        "tool_path_invalid": ("重新选择程序的位置", "locate_tool"),
        "tool_ended_early": ("看看它在窗口里写了什么；多数时候是要更新或重新登录", None),
        "no_terminal": ("安装一个终端，例如 GNOME 终端或 xterm", None),
        "terminal_not_opened": ("在窗口设置里换一个终端", "edit_window"),
        "terminal_not_allowed": (
            "在「系统设置 → 隐私与安全性 → 自动化」里打开，或者换一个终端",
            "open_settings",
        ),
        "window_not_shown": ("看看有没有系统提示在等你点允许，然后再试一次", None),
        "window_not_closed": ("先在那个窗口里退出，再试一次", None),
        "window_failed": ("再打开一次；一直这样就更新这个工具", None),
        "command_unreadable": ("把两边的 ThingPrism 更新到同一个版本", "open_settings"),
        "computer_error": ("再试一次；还不行就导出日志发给维护者", "export_logs"),
        "account_in_use": ("关掉它的窗口，再试一次", None),
        "args_unreadable": ("在窗口设置里改一下启动参数", "edit_window"),
        "working_dir_missing": ("在窗口设置里换一个文件夹", "edit_window"),
        "relay_not_started": ("再试一次；还不行就检查这个代理", "change_proxy"),
        "relay_ended": ("关掉窗口重新打开", None),
        "sign_in_missing": ("登录这个账号", "relogin"),
        "wrong_account": ("用绑定的账号重新登录", "relogin"),
        "others_not_closed": ("退出其他窗口之后再试一次；登录好以后就能同时打开几个", None),
        "sign_in_going_on": ("先在那个窗口里登录", None),
        "tool_store_only": ("改用命令行，或者安装官网下载的版本", "edit_window"),
        "original_open": ("退出已经打开的那个程序，再试一次", None),
        "conversation_open": ("去那个窗口里继续，或者开新对话", None),
        "conversation_not_shared": ("开新对话", None),
        "step_not_finished": ("等它做完再换，或者先停下当前这一步", None),
        "switch_undone": ("看看新账号为什么没有打开，再试一次", None),
        "switch_lost": ("手动打开这个窗口", None),
    }
)
