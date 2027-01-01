"""Why something about a computer did not work, and what helps."""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints
from thingprism.runner import reasons as _of_computers  # noqa: F401 - what the computers themselves say

__all__ = ["reason"]

register_reasons(
    {
        "this_server": ("这台服务器", "This server"),
        "device.tool_install": ("安装 {tool}", "Install {tool}"),
        "device.tool_upgrade": ("升级 {tool}", "Upgrade {tool}"),
        "tool_upgrade_not_there": (
            "{tool} 没有升到 {newest}：{command} 这次装上的是 {version}，软件源里可能还没有新版本，过一阵再试"
        ),
        "tool_upgrade_nothing_newer": "{command} 没有更新的版本，{tool} 现在是 {version}",
        "device_is_server": "这台就是服务器自己，不能断开",
        "device_offline": "「{name}」连不上，请看看它是否开着、有没有打开 ThingPrism",
        "device_silent": "「{name}」一直没有回应",
        "too_often_from_here": (
            "这台电脑问得太频繁，请 {seconds} 秒后再试",
            "This computer asks too often. Try again in {seconds} seconds",
        ),
        "device_restarted": "「{name}」上的 ThingPrism 重启了，这个操作没有做完",
        "device_private": "「{name}」是别人的电脑，只有它的主人能用",
        "device_not_allowed": "「{name}」不允许从这里做这件事",
        "device_no_route": "不在同一个网络",
        "device_route_off": "没有开启",
        "device_leaving": "「{name}」上还有团队的登录要退出，等它下次联网会自动完成",
        "device_newer": (
            "「{name}」上的 ThingPrism 比服务器新，请更新服务器",
            "ThingPrism on “{name}” is newer than the server. Update the server",
        ),
        "device_older": (
            "「{name}」上的 ThingPrism 是旧版本，请更新它",
            "ThingPrism on “{name}” is an older version. Update it",
        ),
        "pairing_only_here": (
            "这个页面是用 {host} 打开的，别的电脑到不了这个地址。用服务器在网络里的地址打开页面，再生成一次",
            "This page was opened as {host}, which other computers cannot reach. Open it by the address "
            "the server has in your network and make a new link",
        ),
        "computer_older": (
            "这台电脑上的 ThingPrism 比服务器旧，请先更新它",
            "ThingPrism on this computer is older than the server. Update it first",
        ),
        "server_older": (
            "服务器上的 ThingPrism 比这台电脑旧，请先更新服务器",
            "ThingPrism on the server is older than on this computer. Update the server first",
        ),
        "device_clock_ahead": (
            "它的时间快了 {minutes} 分钟，请在那台电脑上打开自动对时",
            "Its clock is {minutes} minutes ahead. Turn on automatic time on that computer",
        ),
        "device_clock_behind": (
            "它的时间慢了 {minutes} 分钟，请在那台电脑上打开自动对时",
            "Its clock is {minutes} minutes behind. Turn on automatic time on that computer",
        ),
        "device_owner_only": (
            "这台电脑运行哪些程序，只有它的主人能决定",
            "Only the person whose computer this is decides which programs it runs",
        ),
        "device_is_servers_own": (
            "这台就是服务器自己，只有管理这台服务器的人能在上面运行程序。请连接一台你自己的电脑",
            "This is the server itself. Only whoever runs the server can run programs on it. "
            "Connect a computer of your own",
        ),
        "custom_too_many": "一台电脑最多 {limit} 个自定义工具",
        "custom_in_use": "还有账号在用「{name}」，先删除这些账号",
    }
)
register_hints(
    {
        "device_offline": ("在那台电脑上打开 ThingPrism，然后再试", None),
        "device_silent": ("看看那台电脑是不是睡着了，然后再试", None),
        "device_restarted": ("再试一次", None),
        "device_private": ("请它的主人在「电脑」里打开「团队里的人也能用」", None),
        "device_not_allowed": ("在那台电脑的 ThingPrism 里打开这项允许", None),
        "device_newer": ("在服务器上更新 ThingPrism", "open_settings"),
        "device_older": ("在那台电脑上更新 ThingPrism", None),
    }
)
