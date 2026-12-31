"""Where Kimi Code keeps skills, MCP servers and its standing instructions."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from thingprism.integrations.toolkit.base import EntryShape, JsonServers, McpFile, ToolFiles
from thingprism.integrations.toolkit.servers import Server

from .cc_switch import SERVICES


@dataclass(frozen=True, slots=True, kw_only=True)
class KimiEntry(EntryShape):
    """An address is taken for the current kind of server; one of the old kind says so in ``transport``."""

    def read(self, entry: Mapping[str, Any]) -> Server | None:
        rest = {name: value for name, value in entry.items() if name != "transport"}
        return EntryShape.read(self, rest | {"type": entry.get("transport") or ""})

    def write(self, server: Server, before: Mapping[str, Any] | None = None) -> dict[str, Any]:
        out = EntryShape.write(self, server, before)
        return out | {"transport": "sse"} if server.transport == "sse" else out


TOOLKIT = ToolFiles(
    home=".kimi-code",
    mcp=McpFile(path=".kimi-code/mcp.json", format=JsonServers(), entry=KimiEntry(off=("enabled", False))),
    skills=".kimi-code/skills",
    shared_skills=(".agents/skills",),
    rules=".kimi-code/AGENTS.md",
    services=SERVICES,
)
