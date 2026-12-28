"""MCP servers in the tools' own files: finding them, and switching one on or off for one tool.

The files decide. A server that is switched off in a tool without a switch of its own is taken out
and parked with us, so that switching it on again brings back every setting as it was.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from thingprism.integrations.providers.common.files import read_json, write_json

from .base import McpFile, ToolFiles
from .editing import EditFailed, change
from .places import Places
from .servers import NAME, Server


@dataclass(frozen=True, slots=True, kw_only=True)
class FoundServer:
    name: str
    provider: str
    enabled: bool
    server: Server
    parked: bool = False
    tools_off: tuple[str, ...] | None = None
    """The names of its tools that are switched off here; ``None``: this tool cannot do that."""


def scan(places: Places, provider: str, files: ToolFiles) -> list[FoundServer]:
    """The servers of one tool, switched on or off. Raises ``EditFailed`` when its file is broken."""
    if files.mcp is None:
        return []
    mcp = files.mcp
    entries = _entries(mcp.place(places.home), mcp)
    field = mcp.entry.tools_off
    found = [
        FoundServer(
            name=name,
            provider=provider,
            enabled=mcp.entry.is_on(entry),
            server=server,
            tools_off=tuple(str(tool) for tool in entry.get(field) or ()) if field else None,
        )
        for name, entry in entries.items()
        if (server := mcp.entry.read(entry)) is not None
    ]
    for name, entry in _parked(places).get(provider, {}).items():
        server = mcp.entry.read(entry)
        if name not in entries and server is not None:
            found.append(FoundServer(name=name, provider=provider, enabled=False, server=server, parked=True))
    return found


def switch_on(places: Places, provider: str, files: ToolFiles, name: str, wanted: Server | None) -> None:
    """Switch a server on for a tool. ``wanted`` is what to write when the tool does not have it;
    given for one it has, the entry is brought into line with it."""
    mcp = _file(places, files)
    if not NAME.fullmatch(name):
        raise EditFailed("toolkit_bad_name")
    parked = _parked(places).get(provider, {}).get(name)
    path = mcp.place(places.home)
    before = _entries(path, mcp).get(name) or parked
    if before is None and wanted is None:
        raise EditFailed("toolkit_not_found")
    if wanted is not None:
        if problem := wanted.problem:
            raise EditFailed(problem)
        if wanted.transport == "sse" and not mcp.entry.takes_sse:
            raise EditFailed("toolkit_no_sse")
        known = mcp.entry.read(before) if before else None
        if known is None or not known.same_as(wanted):
            before = mcp.entry.write(wanted, before)
    entry = mcp.entry.switched(before or {}, True) or {}
    _put(path, mcp, name, entry, places)
    if parked is not None:
        _park(places, provider, name, None)


def switch_off(places: Places, provider: str, files: ToolFiles, name: str) -> None:
    mcp = _file(places, files)
    path = mcp.place(places.home)
    entry = _entries(path, mcp).get(name)
    if entry is None:
        return  # off already
    off = mcp.entry.switched(entry, False)
    if off is not None:
        _put(path, mcp, name, off, places)
        return
    _park(places, provider, name, entry)  # first keep it, then take it out
    _put(path, mcp, name, None, places)


def switch_tools(places: Places, provider: str, files: ToolFiles, name: str, off: Sequence[str]) -> bool:
    """Which of the server's own tools the model does not get to see. ``False``: this tool cannot leave
    out single ones, or does not have the server."""
    if files.mcp is None or files.mcp.entry.tools_off is None:
        return False
    path, field = files.mcp.place(places.home), files.mcp.entry.tools_off
    entry = _entries(path, files.mcp).get(name)
    if entry is None:
        return False
    rest = {key: value for key, value in entry.items() if key != field}
    _put(path, files.mcp, name, rest | ({field: list(off)} if off else {}), places)
    return True


def remove(places: Places, provider: str, files: ToolFiles, name: str) -> None:
    """Take a server out of a tool for good. The file's backup still has it."""
    if files.mcp is None:
        return
    path = files.mcp.place(places.home)
    if name in _entries(path, files.mcp):
        _put(path, files.mcp, name, None, places)
    if name in _parked(places).get(provider, {}):
        _park(places, provider, name, None)


# ------------------------------------------------------------------ files


def _file(places: Places, files: ToolFiles) -> McpFile:
    if files.mcp is None:
        raise EditFailed("toolkit_not_supported")
    if not (places.home / files.home).is_dir() and not files.mcp.place(places.home).is_file():
        raise EditFailed("toolkit_tool_missing")
    return files.mcp


def _entries(path: Path, mcp: McpFile) -> dict[str, dict[str, Any]]:
    try:
        text = path.read_text(encoding="utf-8-sig")
        return mcp.format.servers(mcp.format.load(text))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError):
        raise EditFailed("toolkit_file_unreadable") from None


def _put(path: Path, mcp: McpFile, name: str, entry: dict[str, Any] | None, places: Places) -> None:
    form = mcp.format

    def edit(text: str) -> str:
        whole = form.load(text)
        if entry is not None and form.servers(whole).get(name) == entry:
            return text
        after = form.drop(text, name) if entry is None else form.put(text, name, entry)
        # The text was edited in place, so look whether it now says what it should, and nothing else.
        if form.load(after) != form.expected(whole, name, entry):
            raise EditFailed("toolkit_edit_wrong")
        return after

    change(path, edit, places.backups)


def _parked(places: Places) -> dict[str, dict[str, dict[str, Any]]]:
    data = read_json(places.parked)
    return data if isinstance(data, dict) else {}


def _park(places: Places, provider: str, name: str, entry: dict[str, Any] | None) -> None:
    data = _parked(places)
    mine = dict(data.get(provider) or {})
    if entry is None:
        mine.pop(name, None)
    else:
        mine[name] = entry
    try:
        places.own.mkdir(parents=True, exist_ok=True, mode=0o700)
        write_json(places.parked, data | {provider: mine}, mode=0o600)
    except OSError:
        raise EditFailed("toolkit_file_not_written") from None
