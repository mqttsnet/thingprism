"""What the agent (and MCP clients) can do in ThingPrism: one capability per tool, each going through
the same service calls as the pages, with the member's permissions, grants and audit log.

Each file holds the capabilities of one permission domain (``content``, ``publishing``, …), the part
of the permission key before the dot, so a new capability goes in the file of the permission it
declares. Who may call it, the workspace feature it needs and how risky it is come from that key
(``base.Tool``); ``gateway.available`` is the only place they are checked.

Risk levels: ``read`` changes nothing. ``write`` changes something inside ThingPrism; text never
replaces a document directly, it becomes a suggestion the member accepts in the editor. ``publish``
acts on a platform; in an AI task and over MCP it always waits for a member.

Nothing here reaches a platform any other way than the publishing queue and the login check the
pages use: no scraping, no automation of platform pages beyond what a member could start by hand.
"""

from types import ModuleType

from ..schemas import Risk
from . import accounts, ai, content, insights, publishing, research, variants, workspace
from .base import (
    MAX_PUBLISH_TARGETS,
    Args,
    Budget,
    InvalidInput,
    Tool,
    ToolContext,
    as_text,
    parse,
    summarize,
)

DOMAINS: tuple[ModuleType, ...] = (workspace, content, variants, research, accounts, publishing, insights)
"""The domains AI tasks and MCP clients both get, in the order the model sees them."""
MCP_DOMAINS: tuple[ModuleType, ...] = (ai,)
"""Domains only MCP clients get."""

_ORDER = list(Risk)


def _registry(domains: tuple[ModuleType, ...]) -> dict[str, Tool]:
    """Reads first, then changes, then publishing; by domain within each."""
    tools: list[Tool] = [tool for domain in domains for tool in domain.CAPABILITIES]
    return {t.name: t for t in sorted(tools, key=lambda t: _ORDER.index(t.risk))}


TOOLS = _registry(DOMAINS)
MCP_TOOLS = _registry(MCP_DOMAINS)

__all__ = [
    "DOMAINS",
    "MAX_PUBLISH_TARGETS",
    "MCP_DOMAINS",
    "MCP_TOOLS",
    "TOOLS",
    "Args",
    "Budget",
    "InvalidInput",
    "Tool",
    "ToolContext",
    "as_text",
    "parse",
    "summarize",
]
