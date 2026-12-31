"""Where TRAE keeps MCP servers, skills and standing instructions (``~/.trae``)."""

from thingprism.integrations.toolkit.base import EntryShape, JsonServers, McpFile, ToolFiles

TOOLKIT = ToolFiles(
    home=".trae",
    mcp=McpFile(path=".trae/mcp.json", format=JsonServers(), entry=EntryShape()),
    skills=".trae/skills",
    shared_skills=(".agents/skills",),
    rules=".trae/rules.md",
)
