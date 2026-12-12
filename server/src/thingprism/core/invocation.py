"""Who a change is made through: the member on a page (nothing set), or the AI assistant, a schedule or
an MCP client acting for them.

The agent's invocation gateway sets it around each call with ``acting_via``. ``audit.record`` reads
``current_via`` and stores it with the event, so the modules that record their own changes need not
know who called them.
"""

import enum
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


class ViaKind(enum.StrEnum):
    AGENT = "agent"
    """An AI task (a conversation with the assistant); ``ref_id`` is the task."""
    SCHEDULE = "schedule"
    """A task a schedule started; ``ref_id`` is the schedule."""
    MCP = "mcp"
    """An outside client over MCP; ``ref_id`` is its access token."""


@dataclass(frozen=True, slots=True)
class Via:
    kind: ViaKind
    ref_id: uuid.UUID | None
    label: str
    """Shown in the audit log, e.g. 「AI 助手 · 本周复盘」 or 「MCP · Claude Desktop」."""

    @property
    def value(self) -> str:
        """``<kind>:<ref_id>`` (``<kind>:`` without one), stored with each audit event; the audit log
        filters by the kind before the colon."""
        return f"{self.kind.value}:{self.ref_id or ''}"


CURRENT_VIA: ContextVar[Via | None] = ContextVar("thingprism_via", default=None)


@contextmanager
def acting_via(via: Via | None) -> Iterator[Via | None]:
    """Record changes made inside the block as made through ``via``."""
    token = CURRENT_VIA.set(via)
    try:
        yield via
    finally:
        CURRENT_VIA.reset(token)


def current_via() -> Via | None:
    return CURRENT_VIA.get()
