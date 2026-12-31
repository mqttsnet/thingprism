"""Where DeepSeek Harness keeps MCP servers, skills and standing instructions (``~/.dsh``)."""

from thingprism.integrations.toolkit.base import EntryShape, JsonServers, McpFile, ToolFiles

from .cc_switch import SERVICES

TOOLKIT = ToolFiles(
    home=".dsh",
    mcp=McpFile(path=".dsh/mcp.json", format=JsonServers(), entry=EntryShape()),
    skills=".dsh/skills",
    shared_skills=(".agents/skills",),
    rules=".dsh/AGENTS.md",
    services=SERVICES,
)
