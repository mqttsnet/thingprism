"""Why something about a computer did not work, and what helps."""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints
from thingprism.runner import reasons as _of_computers  # noqa: F401 - what the computers themselves say

__all__ = ["reason"]

register_reasons(
    {
        "device_is_server": "这台就是服务器自己，不能断开",
        "device_is_shared": "这台就是服务器自己，整个工作区共用",
        "device_offline": "「{name}」连不上，请看看它是否开着、有没有打开 ThingPrism",
        "device_silent": "「{name}」一直没有回应",
        "device_restarted": "「{name}」上的 ThingPrism 重启了，这个操作没有做完",
        "device_private": "「{name}」是别人的电脑，只有它的主人能用",
        "device_not_allowed": "「{name}」不允许从这里做这件事",
        "device_no_route": "不在同一个网络",
        "device_route_off": "没有开启",
        "device_newer": "「{name}」上的 ThingPrism 版本不一样，请更新到同一个版本",
        "custom_owner_only": "只有这台电脑的主人能添加或修改自定义工具",
        "custom_too_many": "一台电脑最多 {limit} 个自定义工具",
        "custom_in_use": "还有账号在用「{name}」，先删除这些账号",
    }
)
register_hints(
    {
        "device_offline": ("在那台电脑上打开 ThingPrism，然后再试", None),
        "device_silent": ("看看那台电脑是不是睡着了，然后再试", None),
        "device_restarted": ("再试一次", None),
        "device_private": ("请它的主人在「电脑」里改成工作区可用", None),
        "device_not_allowed": ("在那台电脑的 ThingPrism 里打开这项允许", None),
        "device_newer": ("两边都更新到最新版本", "open_settings"),
    }
)
