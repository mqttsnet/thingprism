"""Where WorkBuddy & CodeBuddy keep MCP servers, skills and standing instructions."""

from thingprism.integrations.toolkit.base import EntryShape, JsonServers, McpFile, ToolFiles

from .cc_switch import SERVICES

TOOLKIT = ToolFiles(
    home=".workbuddy",
    mcp=McpFile(
        path=".workbuddy/mcp.json",
        other_paths=(".codebuddy/mcp.json",),
        format=JsonServers(),
        entry=EntryShape(),
    ),
    skills=".workbuddy/skills",
    shared_skills=(".codebuddy/skills", ".agents/skills"),
    rules=".workbuddy/CODEBUDDY.md",
    services=SERVICES,
)
