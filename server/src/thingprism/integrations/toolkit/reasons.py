"""What can go wrong with skills, MCP servers and rules, in words, and what helps."""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints

__all__ = ["reason"]

register_reasons(
    {
        "toolkit_file_unreadable": "这个工具的配置文件读不懂，没有改动它",
        "toolkit_file_not_written": "没能写入配置文件，请检查文件权限",
        "toolkit_file_busy": "配置文件正在被其他程序改动，请稍后再试",
        "toolkit_no_backup": "没能备份原来的配置，所以没有改动它",
        "toolkit_edit_wrong": "改动后的配置和预期不一样，已放弃，原文件没有变",
        "toolkit_tool_missing": "这台电脑上还没有用过这个工具",
        "toolkit_not_supported": "这个工具不支持这类内容",
        "toolkit_not_found": "没有找到它的内容，可能已经被其他程序删除",
        "toolkit_no_sse": "这个工具不支持旧的 SSE 连接方式",
        "toolkit_no_command": "没有写启动命令",
        "toolkit_bad_address": "地址不完整，要以 http:// 或 https:// 开头",
        "toolkit_bad_name": "名字里只能用字母、数字、点、横线和下划线",
        "toolkit_paste_unreadable": "没有认出内容，请粘贴地址、启动命令或配置",
        "toolkit_shared_skill": "它在共用的技能文件夹里，不能只为一个工具停用",
        "toolkit_name_taken": "这个工具里已经有同名的内容",
        "toolkit_skill_unreadable": "技能里没有可以读的 SKILL.md",
        "toolkit_skill_too_big": "技能的文件太多或太大",
        "toolkit_unsafe_package": "技能包里有不安全的路径，没有安装",
        "toolkit_repo_not_found": "没有找到这个 GitHub 仓库或文件夹",
        "toolkit_repo_unreachable": "暂时连不上 GitHub",
        "toolkit_repo_limit": "GitHub 限制了查询次数，请过一小时再试",
        "toolkit_no_skill": "这里没有技能（没有找到 SKILL.md）",
        "mcp_needs_login": "需要登录后才能使用",
        "mcp_not_started": "没有启动成功，请检查命令是否正确",
        "mcp_timeout": "太久没有回应",
        "mcp_ended": "启动后就退出了，请看日志里它的输出",
        "mcp_unreachable": "连不上这个地址",
        "mcp_too_long": "它的回答太长，没有读完",
        "mcp_refused": "对方返回错误 {status}",
        "mcp_not_mcp": "对方不是 MCP 服务",
        "mcp_old_transport": "它用的是旧的 SSE 连接方式，这里没法检查，工具里也许能用",
    }
)
register_hints(
    {
        "toolkit_file_unreadable": ("用编辑器打开它，修正格式后再试", None),
        "toolkit_tool_missing": ("先安装并打开一次这个工具", "locate_tool"),
        "mcp_needs_login": ("登录后再测试一次", "relogin"),
        "mcp_not_started": ("在终端里运行同一条命令，看看缺少什么", None),
    }
)
