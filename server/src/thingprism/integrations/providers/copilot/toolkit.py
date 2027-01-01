"""Where Copilot keeps skills, MCP servers and its standing instructions."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from thingprism.integrations.toolkit.base import EntryShape, JsonServers, McpFile, ToolFiles
from thingprism.integrations.toolkit.servers import Server

from .cc_switch import SERVICES


@dataclass(frozen=True, slots=True, kw_only=True)
class CopilotEntry(EntryShape):
    """Every entry names its kind and which tools of the server may be used; all, unless somebody chose."""

    typed: bool = True

    def write(self, server: Server, before: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return {"tools": ["*"]} | EntryShape.write(self, server, before)


TOOLKIT = ToolFiles(
    home=".copilot",
    # How an entry is switched off in the file is not documented, so one that is off is kept by us.
    mcp=McpFile(path=".copilot/mcp-config.json", format=JsonServers(), entry=CopilotEntry()),
    skills=".copilot/skills",
    shared_skills=(".agents/skills",),
    copies_skills=True,  # whether it follows a link out of its folder is not documented; a copy always works
    rules=".copilot/copilot-instructions.md",
    services=SERVICES,
)
