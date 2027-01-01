"""Why something about skills, MCP servers and rules did not work, beyond what ``integrations.toolkit``
already names."""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints
from thingprism.integrations.toolkit import reasons as _library

__all__ = ["reason"]
_ = _library  # its codes come from the computers and are shown here

register_reasons(
    {
        "toolkit_no_device": "还没有可以用的电脑，请先在一台电脑上打开 ThingPrism",
        "toolkit_owner_only": "「{name}」是别人的电脑，这些会以主人的身份运行，只有主人能添加、修改和检查",
        "toolkit_managed": "它由 {program} 管理，这里只能启用和停用",
        "toolkit_exists": "已经有叫「{name}」的内容",
        "toolkit_many_found": "这里有 {count} 个，请选一个",
        "toolkit_no_update": "已经是最新的了",
        "toolkit_changed_here": "你改过其中 {count} 个文件，更新会换掉它们",
        "toolkit_maybe_changed": "看不出你有没有改过它，更新会换掉现在的文件",
        "toolkit_not_from_github": "它不是从 GitHub 安装的，没法检查新版本",
        "toolkit_no_text": "还没有写内容",
        "toolkit_public_unknown": "只有在这里添加的 MCP 才能提供给其他应用，请重新添加一次",
        "toolkit_sign_in_not_here": "这个 MCP 装在另一台电脑上，请在那台电脑的工具里登录",
        "toolkit_sign_in_local": "本机运行的 MCP 不用在这里登录，请按它的文档填写密钥",
        "toolkit_sign_in_needs_address": "请先设置这台服务器的公开地址（https），登录完才能回到这里",
        "toolkit_public_docker": "在服务器上不能运行这个 MCP，只有远程地址的可以提供给其他应用",
    }
)
register_hints(
    {
        "toolkit_managed": ("在 CC Switch 里修改或删除它", None),
        "toolkit_no_device": ("在电脑页面里连接一台电脑", "open_devices"),
    }
)
