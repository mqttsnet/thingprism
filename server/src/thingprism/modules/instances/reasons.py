"""Why a window did not do what was asked, what helps, and which button helps."""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints
from thingprism.runner import reasons as _of_computers  # noqa: F401 - the computers' own reasons

from .schemas import Fix

__all__ = ["fix_for", "reason"]

register_reasons(
    {
        "conversation.move": "把一个 {tool} 对话移到「{to}」",
        "instance.start": "启动「{name}」",
        "instance.opened": "「{name}」打开了",
        "instance.stop": "关闭「{name}」",
        "instance.closed": "「{name}」关好了",
        "instance.switch": "给「{name}」换账号",
        "instance.changed": "「{name}」换好了账号",
        "window_no_device": "这个窗口原来的电脑已经断开，请选一台电脑",
        "window_no_account": "这个窗口还没有选账号",
        "window_wrong_tool": "这个账号不是 {tool} 的，换一个",
        "account_elsewhere": "「{name}」登录在另一台电脑上，请先在这台电脑上登录",
        "window_not_running": "这个窗口没有开着",
        "window_is_open": "这个窗口还开着，请先关掉",
        "window_not_temporary": "这个窗口不是临时窗口，文件夹本来就是你的",
        "window_is_temporary": "临时窗口不能直接换文件夹，先把它存到别处",
        "temporary_empty": "这个临时窗口还没有打开过，没有东西可以存",
        "note_temporary_goes": (
            "临时窗口「{name}」明天会删除",
            "The temporary window “{name}” will be deleted tomorrow",
        ),
        "note_temporary_keep": (
            "想留下里面的文件，打开它的菜单，选「存到文件夹」",
            "To keep its files, open its menu and choose “Save to a folder”",
        ),
        "window_private": "这个窗口是别人的，只有本人能看和操作",
        "window_no_terminal": (
            "「{name}」是桌面版窗口，不能在终端里打开，请在页面上启动",
            "“{name}” is a window of a desktop app and cannot be opened in a terminal. Start it on the page",
        ),
        "computer_without_owner": (
            "连接这台电脑的人已经不在这个工作区，或者不能用窗口了",
            "Whoever connected this computer is no longer in the workspace, or may not use windows any more",
        ),
        "conversation_not_your_computer": "「{name}」是别人的电脑，对话只能在你自己的电脑之间搬",
        "conversation_not_yours": "这个对话是别人开始的，只有本人能把它搬走",
        "conversation_moving": "这个对话正在搬到另一台电脑，请稍等",
        "conversation_settling": "「{name}」还在收拾这个对话上一次搬动留下的文件，过几秒再试",
        "conversation_computer_gone": "「{name}」已经断开，对话没有搬过去",
        "args_open_earlier": "「{argument}」会接着打开这台电脑上以前的对话，只有电脑的主人能用",
        "window_proxy_gone": "这个窗口自己的代理已经删掉了，先为它另选一个，或者改用账号的代理",
        "conversation_is_there": "这个对话就在这台电脑上",
        "no_account_there": "「{name}」上还没有登录 {tool} 的账号，请先在那里登录",
        "screen_not_reached": "没有连上这个窗口的画面，请再试一次",
        "switch_by_hand": "你手动换的",
        "switch_same_account": "现在用的就是这个账号",
        "window_service_unsupported": "{tool} 还不能在一个窗口里单独用 API Key 或网关",
        "window_service_cli_only": "用 API Key 或网关的窗口只能在终端里打开，桌面版不行",
        "window_service_old_computer": "「{name}」上的 ThingPrism 太旧，更新以后才能打开这种窗口",
    }
)
register_hints(
    {
        "window_no_device": ("在窗口设置里选一台电脑", "edit_window"),
        "window_no_account": ("在窗口设置里选一个账号或号池", "edit_window"),
        "account_elsewhere": ("在这台电脑上登录这个账号，或者换一个账号", "relogin"),
    }
)

FIXES: dict[str, Fix] = {
    "tool_not_found": "tool_path",
    "tool_not_started": "tool_path",
    "window_proxy_gone": "proxy",
    "tool_path_missing": "tool_path",
    "tool_path_invalid": "tool_path",
    "tool_too_old": "tool_update",
    "tool_needs_newer": "tool_update",
    "sign_in_missing": "sign_in",
    "sign_in_needed": "sign_in",
    "wrong_account": "sign_in",
    "wrong_workspace": "sign_in",
    "account_elsewhere": "sign_in",
    "relay_not_started": "proxy",
    "relay_ended": "proxy",
    "vendor_unreachable": "proxy",
    "working_dir_missing": "working_dir",
    "args_unreadable": "working_dir",
    "args_settings_unreadable": "working_dir",
    "original_in_use": "space_busy",
    "original_open": "close_original",
    "conversation_open": "new_conversation",
    "conversation_not_shared": "new_conversation",
    "conversation_unknown": "new_conversation",
}


def fix_for(code: str | None) -> Fix | None:
    """The button beside the reason. ``window_closed`` needs none: the user closed it."""
    if code is None or code in ("window_closed", "window_unknown", "device_offline"):
        return None
    if code.startswith("proxy_"):
        return "proxy"
    return FIXES.get(code, "retry")
