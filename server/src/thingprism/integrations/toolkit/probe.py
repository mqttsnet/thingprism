"""Trying an MCP server once: does it answer, and which tools does it have?

It is started or called like any client would do it, asked for its list of tools and let go. No tool
is run.
"""

import json
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from thingprism.integrations.web import AddressRule

from .client import Link, McpFailed, connect
from .servers import Server

SECONDS = 20.0
MAX_TOOLS = 500
CHARACTERS_PER_TOKEN = 4
"""A rough figure for English and JSON; the page says "about"."""


@dataclass(frozen=True, slots=True)
class McpTool:
    name: str
    title: str = ""
    description: str = ""


@dataclass(frozen=True, slots=True)
class Probed:
    """``problem`` is a registered reason with its parameters; ``None``: it works."""

    tools: tuple[McpTool, ...] = ()
    tokens: int | None = None
    """Roughly what its tools add to every conversation."""
    title: str = ""
    problem: str | None = None
    params: Mapping[str, str | int] = field(default_factory=dict)
    output: tuple[str, ...] = ()
    """The last lines a local server wrote to its error output. Not redacted yet."""


def probe(
    server: Server,
    *,
    environ: Mapping[str, str] | None = None,
    seconds: float = SECONDS,
    addresses: AddressRule | None = None,
) -> Probed:
    """Never raises for a server that does not work."""
    deadline = time.monotonic() + seconds
    link: Link | None = None
    try:
        link = connect(server, environ, addresses)
        hello = link.greet(seconds)
        listed = list_tools(link, hello, max(deadline - time.monotonic(), 1.0))
    except McpFailed as exc:
        return Probed(problem=exc.code, params=exc.params, output=link.output() if link is not None else ())
    finally:
        if link is not None:
            link.close()
    info = hello.get("serverInfo")
    title = str(info.get("title") or info.get("name") or "") if isinstance(info, dict) else ""
    tools = tuple(
        McpTool(str(t["name"]), str(t.get("title") or ""), str(t.get("description") or "")[:500])
        for t in listed
    )
    size = sum(len(json.dumps(tool, ensure_ascii=False)) for tool in listed)
    return Probed(tools=tools, tokens=size // CHARACTERS_PER_TOKEN, title=title[:120])


def list_tools(link: Link, hello: Mapping[str, Any], seconds: float) -> list[dict[str, Any]]:
    """The server's tools as it describes them. ``hello``: what it said in the beginning."""
    capabilities = hello.get("capabilities")
    if not isinstance(capabilities, dict) or "tools" not in capabilities:
        return []
    listed: list[dict[str, Any]] = []
    cursor: Any = None
    while len(listed) < MAX_TOOLS:
        page = link.call("tools/list", {"cursor": cursor} if cursor else {}, seconds)
        found = page.get("tools")
        listed += (
            [t for t in found if isinstance(t, dict) and t.get("name")] if isinstance(found, list) else []
        )
        cursor = page.get("nextCursor")
        if not cursor:
            break
    return listed[:MAX_TOOLS]


def as_dict(found: Probed) -> dict[str, Any]:
    return {
        "tools": [{"name": t.name, "title": t.title, "description": t.description} for t in found.tools],
        "tokens": found.tokens,
        "title": found.title,
        "problem": found.problem,
        "params": dict(found.params),
        "output": list(found.output),
    }
