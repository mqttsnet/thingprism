"""Where Gemini CLI keeps MCP servers, skills and standing instructions (``~/.gemini``)."""

from thingprism.integrations.toolkit.base import EntryShape, JsonServers, McpFile, ToolFiles

TOOLKIT = ToolFiles(
    home=".gemini",
    mcp=McpFile(path=".gemini/settings.json", format=JsonServers(), entry=EntryShape()),
    skills=".gemini/skills",
    shared_skills=(".agents/skills",),
    rules=".gemini/GEMINI.md",
)
