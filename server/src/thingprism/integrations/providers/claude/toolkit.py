"""Where Claude Code keeps skills, MCP servers and rules.

``~/.claude.json`` also holds the account and the state of the program, so only the entry of the one
server is ever changed. It has no switch for a server that applies to all projects.
"""

from thingprism.integrations.toolkit.base import EntryShape, JsonServers, McpFile, ToolFiles

from .cc_switch import SERVICES

TOOLKIT = ToolFiles(
    home=".claude",
    mcp=McpFile(path=".claude.json", format=JsonServers(), entry=EntryShape(typed=True)),
    skills=".claude/skills",
    rules=".claude/CLAUDE.md",
    services=SERVICES,
)
