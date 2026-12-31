"""Where OpenCode keeps skills, MCP servers and standing instructions.

Version 2 moved the MCP servers (``mcp.servers.<name>`` instead of ``mcp.<name>``) and turned the switch
around (``disabled`` instead of ``enabled``). A file that has servers in the former way is read by a former
version, which would not start with anything else in there: it stays the way it is. Everything outside this
file only sees the new way.
"""

import copy
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from thingprism.integrations.toolkit import jsonc
from thingprism.integrations.toolkit.base import EntryShape, JsonServers, McpFile, ToolFiles
from thingprism.integrations.toolkit.servers import Server

from .cc_switch import SERVICES

_KNOWN = ("type", "command", "environment", "url", "headers", "disabled")
_KINDS = ("local", "remote")
OFF = ("disabled", True)


@dataclass(frozen=True, slots=True, kw_only=True)
class OpenCodeEntry(EntryShape):
    """The command and its arguments are one list, and ``type`` says local or remote."""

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


@dataclass(frozen=True, slots=True)
class OpenCodeServers(JsonServers):
    """Both ways of writing them, each kept as it is found."""

    key: str = "mcp"

    def servers(self, whole: dict[str, Any]) -> dict[str, dict[str, Any]]:
        return {name: _as_now(e) for name, e in _former(whole).items()} | _current(whole)

    def put(self, text: str, name: str, entry: dict[str, Any]) -> str:
        whole = self.load(text) if text.strip() else {}
        return jsonc.set_entry(text, self._path(whole, name), self._written(whole, name, entry))

    def drop(self, text: str, name: str) -> str:
        return jsonc.remove_entry(text, self._path(self.load(text), name)) if text.strip() else text

    def expected(self, whole: dict[str, Any], name: str, entry: dict[str, Any] | None) -> dict[str, Any]:
        out = copy.deepcopy(whole)
        *above, last = self._path(whole, name)
        place: dict[str, Any] = out
        for key in above:
            if entry is None and key not in place:
                return out
            place = place.setdefault(key, {})
        if entry is None:
            place.pop(last, None)
        else:
            place[last] = self._written(whole, name, entry)
        return out

    def _path(self, whole: dict[str, Any], name: str) -> tuple[str, ...]:
        return (self.key, name) if self._is_former(whole, name) else (self.key, "servers", name)

    @staticmethod
    def _is_former(whole: dict[str, Any], name: str) -> bool:
        """Where this one is; for a new one, where the others are."""
        former, current = _former(whole), _current(whole)
        return name in former or (name not in current and bool(former) and not current)

    def _written(self, whole: dict[str, Any], name: str, entry: dict[str, Any]) -> dict[str, Any]:
        return _as_before(entry) if self._is_former(whole, name) else entry


def _current(whole: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    mcp = whole.get("mcp")
    found = mcp.get("servers") if isinstance(mcp, dict) else None
    if not isinstance(found, dict) or found.get("type") in _KINDS:  # a former server called "servers"
        return {}
    return {name: entry for name, entry in found.items() if isinstance(entry, dict)}


def _former(whole: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    mcp = whole.get("mcp")
    if not isinstance(mcp, dict):
        return {}
    return {name: e for name, e in mcp.items() if isinstance(e, dict) and e.get("type") in _KINDS}


def _as_now(entry: Mapping[str, Any]) -> dict[str, Any]:
    rest = {name: value for name, value in entry.items() if name != "enabled"}
    return rest | {OFF[0]: OFF[1]} if entry.get("enabled") is False else rest


def _as_before(entry: Mapping[str, Any]) -> dict[str, Any]:
    rest = {name: value for name, value in entry.items() if name != OFF[0]}
    return rest | {"enabled": False} if entry.get(OFF[0]) is True else rest


TOOLKIT = ToolFiles(
    home=".config/opencode",
    mcp=McpFile(
        path=".config/opencode/opencode.json",
        other_paths=(".config/opencode/opencode.jsonc",),
        format=OpenCodeServers(),
        entry=OpenCodeEntry(off=OFF),
    ),
    skills=".config/opencode/skills",
    shared_skills=(".agents/skills", ".claude/skills"),
    rules=".config/opencode/AGENTS.md",
    services=SERVICES,
)
