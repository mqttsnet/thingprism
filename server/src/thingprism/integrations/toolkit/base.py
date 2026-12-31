"""Where a tool keeps its skills, MCP servers and rules. Each tool's folder exports one ``ToolFiles``.

A tool says what is particular to it: the paths, the shape of an entry, how one is switched off. How
a file is changed without harming the rest of it is the same for all and lives in ``editing``.
All paths are relative to the user's home directory, which is always passed in.
"""

import copy
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from . import jsonc, tomlfile
from .cc_switch import Services
from .servers import Server


class McpFormat(Protocol):
    """The file that holds the MCP servers, as text."""

    def load(self, text: str) -> dict[str, Any]:
        """Everything in it. Raises ``ValueError``."""
        ...

    def servers(self, whole: dict[str, Any]) -> dict[str, dict[str, Any]]: ...

    def put(self, text: str, name: str, entry: dict[str, Any]) -> str: ...

    def drop(self, text: str, name: str) -> str: ...

    def expected(self, whole: dict[str, Any], name: str, entry: dict[str, Any] | None) -> dict[str, Any]:
        """``whole`` after the change (``None``: without the entry), to check the new text against."""
        ...


@dataclass(frozen=True, slots=True)
class JsonServers:
    """``{"mcpServers": {name: {…}}}``, comments allowed."""

    key: str = "mcpServers"

    def load(self, text: str) -> dict[str, Any]:
        whole = jsonc.loads(text)
        if not isinstance(whole, dict):
            raise jsonc.NotJson("not an object")
        return whole

    def servers(self, whole: dict[str, Any]) -> dict[str, dict[str, Any]]:
        return _entries(whole.get(self.key))

    def put(self, text: str, name: str, entry: dict[str, Any]) -> str:
        return jsonc.set_entry(text, (self.key, name), entry)

    def drop(self, text: str, name: str) -> str:
        return jsonc.remove_entry(text, (self.key, name))

    def expected(self, whole: dict[str, Any], name: str, entry: dict[str, Any] | None) -> dict[str, Any]:
        return _changed(whole, self.key, name, entry)


@dataclass(frozen=True, slots=True)
class TomlServers:
    """``[mcp_servers.name]``."""

    table: str = "mcp_servers"

    def load(self, text: str) -> dict[str, Any]:
        return tomlfile.loads(text)

    def servers(self, whole: dict[str, Any]) -> dict[str, dict[str, Any]]:
        return _entries(whole.get(self.table))

    def put(self, text: str, name: str, entry: dict[str, Any]) -> str:
        return tomlfile.set_entry(text, self.table, name, entry)

    def drop(self, text: str, name: str) -> str:
        return tomlfile.remove_entry(text, self.table, name)

    def expected(self, whole: dict[str, Any], name: str, entry: dict[str, Any] | None) -> dict[str, Any]:
        return _changed(whole, self.table, name, entry)


def _entries(value: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(value, dict):
        return {}
    return {name: entry for name, entry in value.items() if isinstance(entry, dict)}


def _changed(whole: dict[str, Any], key: str, name: str, entry: dict[str, Any] | None) -> dict[str, Any]:
    out = copy.copy(whole)
    servers = dict(out.get(key) or {})
    if entry is None:
        servers.pop(name, None)
    else:
        servers[name] = entry
    if servers or key in whole:
        out[key] = servers
    return out


@dataclass(frozen=True, slots=True, kw_only=True)
class EntryShape:
    """How one server is written down. The defaults are the shape most tools share; a tool that
    differs changes the names, or overrides ``read`` and ``write``."""

    url: str = "url"
    urls: tuple[str, ...] = ()
    """Other names of the address that are understood, but not written."""
    headers: str = "headers"
    typed: bool = False
    """Writes ``type``: ``stdio``, ``http`` or ``sse``."""
    takes_sse: bool = True
    off: tuple[str, bool] | None = None
    """The field and value that switch an entry off where it stands. ``None``: the tool has no such
    field, so the entry is taken out and kept by us."""

    tools_off: str | None = None
    """The field with the names of single tools that are switched off, if the tool knows that."""

    def read(self, entry: Mapping[str, Any]) -> Server | None:
        """``None``: this is not a server we understand; it is left alone."""
        known = {"type", "command", "args", "env", "cwd", self.url, *self.urls, self.headers}
        if self.off:
            known.add(self.off[0])
        extra = {name: value for name, value in entry.items() if name not in known}
        address = next((entry[name] for name in (self.url, *self.urls) if _text(entry.get(name))), "")
        if _text(entry.get("command")):
            return Server(
                transport="stdio",
                command=entry["command"],
                args=tuple(str(arg) for arg in entry.get("args") or ()),
                env=_texts(entry.get("env")),
                cwd=_text(entry.get("cwd")),
                extra=extra,
            )
        if address:
            sse = str(entry.get("type", "")).lower() == "sse"
            headers = _texts(entry.get(self.headers))
            return Server(transport="sse" if sse else "http", url=address, headers=headers, extra=extra)
        return None

    def write(self, server: Server, before: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """The entry for a server. Settings that only this tool knows are kept from ``before``."""
        kept = self.read(before) if before else None
        out: dict[str, Any] = {"type": server.transport} if self.typed else {}
        if server.transport == "stdio":
            out |= {"command": server.command, "args": list(server.args)}
            if server.env:
                out["env"] = dict(server.env)
            if server.cwd:
                out["cwd"] = server.cwd
        else:
            out[self.url] = server.url
            if server.headers:
                out[self.headers] = dict(server.headers)
        return out | dict(kept.extra if kept else server.extra)

    def is_on(self, entry: Mapping[str, Any]) -> bool:
        return self.off is None or entry.get(self.off[0]) is not self.off[1]

    def switched(self, entry: Mapping[str, Any], on: bool) -> dict[str, Any] | None:
        """The entry switched on or off; ``None`` when switching off means taking it out."""
        if self.off is None:
            return dict(entry) if on else None
        name, value = self.off
        rest = {key: item for key, item in entry.items() if key != name}
        return rest if on else rest | {name: value}


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _texts(value: Any) -> dict[str, str]:
    return {str(k): str(v) for k, v in value.items()} if isinstance(value, Mapping) else {}


@dataclass(frozen=True, slots=True, kw_only=True)
class McpFile:
    path: str
    format: McpFormat
    entry: EntryShape = EntryShape()
    other_paths: tuple[str, ...] = ()
    """Other names the tool gives the file; the one that exists is used."""

    def place(self, home: Path) -> Path:
        names = (self.path, *self.other_paths)
        return next((home / name for name in names if (home / name).is_file()), home / self.path)


@dataclass(frozen=True, slots=True, kw_only=True)
class ToolFiles:
    home: str
    """The tool's own directory. Without it the tool was never used here, and nothing is written."""
    mcp: McpFile | None = None
    skills: str | None = None
    """The folder in which every skill has a folder of its own."""
    shared_skills: tuple[str, ...] = ()
    """Folders the tool reads as well although they belong to all tools. What is in them is on for
    this tool and cannot be switched off for it alone."""
    copies_skills: bool = False
    """The tool does not follow links out of its folder, so skills are copied."""
    rules: str | None = None
    """The file with the standing instructions."""
    services: Services | None = None
    """How another program, CC Switch, keeps the services with an API key that it switches the tool to."""

    @property
    def supports(self) -> tuple[str, ...]:
        has = {"skills": self.skills, "mcp": self.mcp, "rules": self.rules}
        return tuple(name for name, value in has.items() if value)
