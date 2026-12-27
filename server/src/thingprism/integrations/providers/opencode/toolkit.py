"""Where OpenCode keeps skills, MCP servers and rules. A server is written in a way of its own: the
command and its arguments are one list, and ``type`` says local or remote."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from thingprism.integrations.toolkit.base import EntryShape, JsonServers, McpFile, ToolFiles
from thingprism.integrations.toolkit.servers import Server

_KNOWN = ("type", "command", "environment", "url", "headers", "enabled")


@dataclass(frozen=True, slots=True, kw_only=True)
class OpenCodeEntry(EntryShape):
    def read(self, entry: Mapping[str, Any]) -> Server | None:
        extra = {name: value for name, value in entry.items() if name not in _KNOWN}
        if entry.get("type") == "remote" and isinstance(entry.get("url"), str):
            headers = {str(k): str(v) for k, v in (entry.get("headers") or {}).items()}
            return Server(transport="http", url=entry["url"], headers=headers, extra=extra)
        command = entry.get("command")
        if not isinstance(command, list) or not command:
            return None
        env = {str(k): str(v) for k, v in (entry.get("environment") or {}).items()}
        words = tuple(str(word) for word in command)
        return Server(transport="stdio", command=words[0], args=words[1:], env=env, extra=extra)

    def write(self, server: Server, before: Mapping[str, Any] | None = None) -> dict[str, Any]:
        kept = self.read(before) if before else None
        out: dict[str, Any]
        if server.transport == "stdio":
            out = {"type": "local", "command": [server.command, *server.args]}
            if server.env:
                out["environment"] = dict(server.env)
        else:
            out = {"type": "remote", "url": server.url}
            if server.headers:
                out["headers"] = dict(server.headers)
        return out | dict(kept.extra if kept else server.extra)


TOOLKIT = ToolFiles(
    home=".config/opencode",
    mcp=McpFile(
        path=".config/opencode/opencode.json",
        other_paths=(".config/opencode/opencode.jsonc",),
        format=JsonServers("mcp"),
        entry=OpenCodeEntry(off=("enabled", False)),
    ),
    skills=".config/opencode/skills",
    shared_skills=(".agents/skills", ".claude/skills"),
    rules=".config/opencode/AGENTS.md",
)
