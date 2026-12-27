"""Where Cursor keeps skills and MCP servers. Its own rules for all projects are in its settings, not
in a file."""

from thingprism.integrations.toolkit.base import EntryShape, JsonServers, McpFile, ToolFiles

TOOLKIT = ToolFiles(
    home=".cursor",
    mcp=McpFile(path=".cursor/mcp.json", format=JsonServers(), entry=EntryShape()),
    skills=".cursor/skills",
    shared_skills=(".agents/skills", ".claude/skills", ".codex/skills"),
)
