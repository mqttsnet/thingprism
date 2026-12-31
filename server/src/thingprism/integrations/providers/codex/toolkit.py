"""Where Codex keeps skills, MCP servers and rules."""

from thingprism.integrations.toolkit.base import EntryShape, McpFile, TomlServers, ToolFiles

from .cc_switch import SERVICES

TOOLKIT = ToolFiles(
    home=".codex",
    mcp=McpFile(
        path=".codex/config.toml",
        format=TomlServers(),
        entry=EntryShape(
            headers="http_headers", takes_sse=False, off=("enabled", False), tools_off="disabled_tools"
        ),
    ),
    skills=".codex/skills",
    shared_skills=(".agents/skills",),
    rules=".codex/AGENTS.md",
    services=SERVICES,
)
