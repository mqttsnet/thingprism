"""Who a change is made through: the member on a page (nothing set), an application that asks over MCP, or
another computer of the same person whose list this one follows.

The MCP module sets it around each call with ``acting_via``, and ``modules/sync`` when it takes over what
was changed elsewhere. ``audit.record`` reads ``current_via`` and stores it with the event, so the modules
that record their own changes need not know who called them.
"""

import enum
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


class ViaKind(enum.StrEnum):
    MCP = "mcp"
    """An outside client over MCP; ``ref_id`` is the application at the gateway."""
    SYNC = "sync"
    """The change was made on another computer (``modules/sync``)."""
    TERMINAL = "terminal"
    """By the owner of a connected computer, in a terminal there (``thingprism open``); ``ref_id`` is the
    computer."""


@dataclass(frozen=True, slots=True)
class Via:
    kind: ViaKind
    ref_id: uuid.UUID | None
    label: str
    """Shown in the audit log, e.g. 「应用 · Cherry Studio」."""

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
