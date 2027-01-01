"""What can go wrong with an official tool, in words, and what helps. Shared by all vendors.

A vendor's own cases are registered in its folder. ``{tool}`` and ``{vendor}`` are names, filled in
where the reason is made.
"""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints

__all__ = ["reason"]

register_reasons(
    {
        "args_settings_unreadable": "启动参数里 {argument} 的内容读不懂。照这样打开，"
        "密钥可能会发到别的地址，所以没有打开",
        "conversation_there": "那台电脑上已经有这个对话了",
        "conversation_not_opened": "对话传过去后打不开，原来的还在，请再试一次",
        "conversation_not_written": "对话没有写到那台电脑上，可能是空间不够；原来的还在",
        "working_dir_too_long": "这个文件夹的路径太长，请换一个短一点的",
        "custom_command_unclear": "看不懂这条命令，请检查引号，只写程序和参数",
        "custom_not_absolute": "请写程序的名字，或者从头写完整的路径",
        "custom_bad_variable": "变量名只能有字母、数字和下划线，不能用数字开头",
        "custom_variable_taken": "这个变量有别的用途，不能用来放账号数据，请看这个工具的说明书",
        "reset_not_offered": "{tool} 的重置只能在官网用",
        "reset_tool_too_old": "这个版本的 {tool} 还不能直接用重置，没有用掉。先更新它，或者去官网用",
        "reset_unsure": "没有等到回答，不知道这次重置用掉了没有。可以再试一次，不会多用一次",
        "tool_not_found": "这台电脑上没有找到 {tool}",
        "tool_not_started": "{tool} 没有启动成功，请重新安装它再试",
        "tool_timeout": "{tool} 没有回应，请稍后再试",
        "tool_ended": "{tool} 意外退出，请看日志里它的输出",
        "tool_answer": "{tool} 的回答读不懂，请看日志",
        "tool_too_old": "这个版本的 {tool} 太旧，请先更新",
        "tool_needs_newer": (
            "这台电脑上的 {tool} 是 {here}，要更新到 {needed} 才能打开",
            "{tool} on this computer is version {here}. Update it to {needed} to open it",
        ),
        "tool_ignores_proxy": "{tool} 不会完全走代理，会露出这台电脑的真实 IP，所以有代理的账号不能用它",
        "tool_switch_shell_first": "终端里已经设置了 {name}，{tool} 会先用它，写进配置文件的不会生效",
        "vendor_unreachable": "连不上 {vendor}，请检查网络或这个账号的代理",
        "vendor_busy": "{vendor} 暂时不能用，请稍后再试",
        "quota_not_reported": "{tool} 这次没有给出额度",
        "quota_when_used": "{tool} 只在用的时候报出额度：打开窗口用一次，或者点「刷新」问一次",
        "quota_way_off": "这个版本的 {tool} 查额度会动用模型，已经不再这样查；打开窗口用一次就会更新",
        "quota_too_often": "读得太频繁，过一会儿再试",
        "sign_in_needed": "{tool} 的登录已经失效，请重新登录",
        "sign_in_failed": "{tool} 没有完成登录，请看日志里它的输出",
        "sign_in_timeout": "太久没有完成登录，请重新开始",
        "sign_in_cancelled": "已取消登录",
        "sign_in_declined": "登录页上没有同意授权，请重新登录",
        "sign_in_not_found": "{tool} 说登录完成了，但这个账号的文件夹里没有找到登录",
        "sign_in_not_waiting": "这次登录已经结束，请重新开始",
        "sign_in_no_paste": "这种方式不用粘贴内容",
        "port_busy": "登录要用的端口被别的程序占用，关掉其他登录窗口再试",
        "paste_empty": "还没有贴内容",
        "paste_not_code": "这不像页面上显示的验证码，请整段复制",
        "paste_code_refused": "验证码不对或已过期，请重新开始登录",
        "paste_not_address": "这不是一个完整的地址，请从地址栏整段复制",
        "paste_first_link": "这是第 1 步的链接，要贴登录之后的地址",
        "paste_wrong_address": "这不是登录后的地址，等页面跳转之后再复制",
        "paste_no_code": "这个地址里没有登录结果，等页面跳转之后再复制",
        "paste_other_sign_in": "这是另一次登录的地址，请贴这一次的",
        "api_key_missing": "还没有填 API Key",
        "api_key_refused": "这个 API Key 不能用，请检查有没有复制完整",
        "api_key_unclear": "{vendor} 没有给出明确的回答，没法确认这个 API Key",
    }
)
register_hints(
    {
        "args_settings_unreadable": ("在窗口设置里改一下启动参数", "edit_window"),
        "tool_not_found": ("安装它，或者告诉我装在哪里", "locate_tool"),
        "tool_not_started": ("重新安装它，或者指定另一个位置", "locate_tool"),
        "tool_timeout": ("再试一次；一直这样就更新这个工具", None),
        "tool_ended": ("看看下面它自己的输出，多数时候更新一下就好", None),
        "tool_answer": ("更新这个工具再试；还不行就导出日志", "export_logs"),
        "tool_too_old": ("更新这个工具之后再试", None),
        "tool_needs_newer": ("点「更新」，装好后再打开", None),
        "tool_ignores_proxy": ("等官方修好；或者给它用一个没有代理的账号", None),
        "tool_switch_shell_first": ("从 ~/.zshrc 这类文件里去掉这一行，重启 ThingPrism 再切换", None),
        "vendor_unreachable": ("检查网络，或者给这个账号换一个代理", "change_proxy"),
        "sign_in_needed": ("重新登录这个账号", "relogin"),
        "sign_in_failed": ("重新开始，或者换一种登录方式", "relogin"),
        "sign_in_timeout": ("重新开始登录", "relogin"),
        "sign_in_declined": ("重新开始，在登录页上点同意", "relogin"),
        "sign_in_not_found": ("更新这个工具，然后重新登录", "relogin"),
        "port_busy": ("关掉其他正在登录的窗口，再重新开始", "relogin"),
        "paste_code_refused": ("重新开始登录，整段复制验证码", "relogin"),
        "api_key_refused": ("重新复制 API Key", "relogin"),
    }
)
