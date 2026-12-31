"""Where Grok Build keeps skills, MCP servers and rules. It also reads the skills of Claude Code and
Cursor."""

from thingprism.integrations.toolkit.base import EntryShape, McpFile, TomlServers, ToolFiles

from .cc_switch import SERVICES

TOOLKIT = ToolFiles(
    home=".grok",
    mcp=McpFile(path=".grok/config.toml", format=TomlServers(), entry=EntryShape(off=("enabled", False))),
    skills=".grok/skills",
    shared_skills=(".agents/skills", ".claude/skills", ".cursor/skills"),
    rules=".grok/AGENTS.md",
    services=SERVICES,
)
