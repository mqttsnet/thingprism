"""Where Antigravity (app and ``agy``) keeps skills, MCP servers and rules: under ``~/.gemini``.

Several of its versions refuse skills that are links to another folder, so they get copies.
"""

from thingprism.integrations.toolkit.base import EntryShape, JsonServers, McpFile, ToolFiles

from .cc_switch import SERVICES

TOOLKIT = ToolFiles(
    home=".gemini",
    mcp=McpFile(
        path=".gemini/config/mcp_config.json",
        format=JsonServers(),
        entry=EntryShape(
            url="serverUrl",
            urls=("url", "httpUrl"),
            takes_sse=False,
            off=("disabled", True),
            tools_off="disabledTools",
        ),
    ),
    skills=".gemini/config/skills",
    copies_skills=True,
    rules=".gemini/GEMINI.md",
    services=SERVICES,
)
