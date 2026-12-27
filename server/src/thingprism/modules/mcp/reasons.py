"""Why something did not work for a program that is connected over MCP."""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints

__all__ = ["reason"]

register_reasons(
    {
        "gateway_no_mcp": "这个应用没有开启 MCP",
        "mcp_app_owner_gone": "连接这个应用的人已经不在工作区了，请重新连接一次",
        "mcp_only_here": "会改动东西的操作只能在运行 ThingPrism 的这台电脑上使用",
        "mcp_read_only": "这个令牌只能查看，不能改动",
        "mcp_server_failed": "「{name}」没有正常工作，它的工具暂时不能用",
    }
)
register_hints(
    {
        "mcp_server_failed": ("在技能 · MCP 页面里测试它", "open_toolkit"),
        "mcp_read_only": ("新建一个可修改的令牌", None),
    }
)
