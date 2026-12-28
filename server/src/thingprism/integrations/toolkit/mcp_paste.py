"""MCP servers in what a user pasted: an address, a command line, or a piece of configuration in the
form of any tool."""

import shlex
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from . import jsonc, tomlfile
from .editing import EditFailed
from .servers import Server

Reader = Callable[[Mapping[str, Any]], Server | None]
"""``EntryShape.read`` of a tool."""

MAX_COMMAND = 4000
_RUNNERS = frozenset(
    [
        "npx",
        "bunx",
        "uvx",
        "pnpm",
        "yarn",
        "npm",
        "node",
        "python",
        "python3",
        "docker",
        "uv",
        "deno",
        "cmd",
        "dlx",
        "run",
        "exec",
        "tool",
        "/c",
    ]
)
"""Words of a command line that only say how the server is run."""
_COMMON = frozenset(["mcp", "www", "api", "com", "net", "org", "io", "dev", "app", "ai", "cn", "co"])


@dataclass(frozen=True, slots=True)
class Pasted:
    name: str
    server: Server


def read_paste(text: str, readers: Iterable[Reader]) -> list[Pasted]:
    """Raises ``EditFailed`` when there is no server in it."""
    text = text.strip()
    readers = list(readers)
    if text.startswith("{"):
        return _from_config(_json(text), readers)
    if "[mcp_servers" in text:
        return _from_config(_toml(text), readers)
    if text.lower().startswith(("http://", "https://")) and len(text.split()) == 1:
        server = Server(transport="sse" if text.rstrip("/").endswith("/sse") else "http", url=text)
        if problem := server.problem:
            raise EditFailed(problem)
        return [Pasted(_name_of_address(text), server)]
    return [_from_command(text)]


def _json(text: str) -> dict[str, Any]:
    try:
        data = jsonc.loads(text)
    except (ValueError, RecursionError):
        raise EditFailed("toolkit_paste_unreadable") from None
    for key in ("mcpServers", "servers", "mcp"):
        if isinstance(data.get(key), dict):
            return data[key]
    if any(isinstance(data.get(name), str | list) for name in ("command", "url", "serverUrl", "httpUrl")):
        return {str(data.get("name") or ""): data}  # one entry without its name
    return data


def _toml(text: str) -> dict[str, Any]:
    try:
        found = tomlfile.loads(text).get("mcp_servers")
    except (ValueError, RecursionError):  # nested without end is no configuration either
        raise EditFailed("toolkit_paste_unreadable") from None
    return found if isinstance(found, dict) else {}


def _from_config(entries: dict[str, Any], readers: list[Reader]) -> list[Pasted]:
    found: list[Pasted] = []
    for name, entry in entries.items():
        if not isinstance(entry, dict):
            continue
        servers = (read(entry) for read in readers)
        server = next((s for s in servers if s is not None and s.problem is None), None)
        if server is not None:
            found.append(Pasted(name or _name_of(server), server.plain()))
    if not found:
        raise EditFailed("toolkit_paste_unreadable")
    return found


def _from_command(text: str) -> Pasted:
    if "\n" in text or len(text) > MAX_COMMAND:
        raise EditFailed("toolkit_paste_unreadable")
    try:
        words = shlex.split(text)
    except ValueError:
        raise EditFailed("toolkit_paste_unreadable") from None
    env: dict[str, str] = {}
    while words and "=" in words[0] and words[0].partition("=")[0].isidentifier():
        name, _, value = words.pop(0).partition("=")
        env[name] = value
    if not words:
        raise EditFailed("toolkit_paste_unreadable")
    server = Server(transport="stdio", command=words[0], args=tuple(words[1:]), env=env)
    return Pasted(_name_of(server), server)


# ------------------------------------------------------------------ a name for it


def _name_of(server: Server) -> str:
    return _name_of_address(server.url) if server.url else _name_of_command([server.command, *server.args])


def _name_of_command(words: list[str]) -> str:
    """``npx -y @playwright/mcp@latest`` is ``playwright``."""
    telling = [w for w in words if not w.startswith("-") and w.rsplit("/", 1)[-1].lower() not in _RUNNERS]
    word = (telling or words)[0].removeprefix("@").split("@")[0]
    maker, _, package = word.rpartition("/")
    for beginning in ("mcp-server-", "server-", "mcp-"):
        package = package.removeprefix(beginning)
    package = package.removesuffix("-mcp").removesuffix("-server")
    return _clean(maker.rsplit("/", 1)[-1] if package in ("", "mcp", "server") and maker else package)


def _name_of_address(url: str) -> str:
    labels = (urlsplit(url).hostname or "mcp").split(".")
    return _clean(next((label for label in labels if label not in _COMMON), labels[0]))


def _clean(name: str) -> str:
    kept = "".join(c if (c.isascii() and c.isalnum()) or c in "._-" else "-" for c in name).strip("-.")
    return kept[:60] or "mcp"
