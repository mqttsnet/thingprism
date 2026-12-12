"""The AI runtime's hook bus: modules plug cross-cutting work into every tool call, whoever makes it
(an AI task, a schedule or an MCP client), without the agent knowing them. The agent's gateway
(``modules.agent.gateway.invoke``) asks ``pre_tool_use`` before each call and tells
``post_tool_use`` / ``post_tool_use_failure`` after it. No hooks are built in yet.

Handlers run in order, synchronously, on the thread of the run, so they must be quick: read the
database, compute, and queue anything that goes out (mail, push, webhooks) as a background job
instead of waiting for it. A handler slower than ``SLOW_MS`` is logged.

Two kinds of event:

- **Gates** (``gate``): ``pre_tool_use``. Each handler returns a
  ``Verdict`` or ``None`` (no opinion). Verdicts merge as deny > ask > allow, and a handler that
  raises counts as ``ask``: better to ask a member once more than to let something through. A gate
  can only make a call stricter. ``allow`` never removes an approval the call needs anyway, and no
  handler can change the arguments, so the approval card shows exactly what will run.
- **Observers** (``emit``): everything else. Return values are ignored and a handler that raises is
  logged, never stopping the run.

Code that members upload (skills, MCP servers) never becomes a hook: the server runs no user code.
"""

import enum
import logging
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from thingprism.core.invocation import Via

log = logging.getLogger(__name__)

SLOW_MS = 200


class HookEvent(enum.StrEnum):
    """Named after Claude Code's hook events. Only events the runtime raises are listed: a handler for
    an event nothing raises would never run."""

    PRE_TOOL_USE = "pre_tool_use"
    POST_TOOL_USE = "post_tool_use"
    POST_TOOL_USE_FAILURE = "post_tool_use_failure"


GATES = frozenset({HookEvent.PRE_TOOL_USE})


class Decision(enum.StrEnum):
    ALLOW = "allow"
    ASK = "ask"
    """Wait for a member's approval even if the call would not need one."""
    DENY = "deny"


_RANK = {Decision.ALLOW: 0, Decision.ASK: 1, Decision.DENY: 2}


@dataclass(frozen=True, slots=True)
class Verdict:
    decision: Decision
    reason: str = ""
    """In Chinese. The model sees it for ``deny``; the approval card shows it for ``ask``."""


ALLOW = Verdict(Decision.ALLOW)


# ---------------------------------------------------------------- payloads


@dataclass(frozen=True, slots=True)
class ToolUse:
    """A tool about to run (``pre_tool_use``). Asked again when an approved call runs: a ``deny`` still
    stops it, an ``ask`` is already answered."""

    workspace_id: uuid.UUID
    user_id: uuid.UUID
    """The member it runs as: who asked, or who approved it."""
    tool: str
    risk: str
    """``read``, ``write`` or ``publish``."""
    arguments: Mapping[str, Any]
    via: Via
    """Who it runs through: an AI task, a schedule or an MCP client."""
    task_id: uuid.UUID | None = None
    """The task it is kept in: an AI task, or an MCP client's record for the day (none for an MCP
    client's read, which is not kept)."""


@dataclass(frozen=True, slots=True)
class ToolOutcome:
    """A tool that ran (``post_tool_use``) or failed (``post_tool_use_failure``)."""

    use: ToolUse
    duration_ms: int
    error: str | None = None


# ---------------------------------------------------------------- the bus

Handler = Callable[[Any], Verdict | None]


@dataclass(slots=True)
class _Registration:
    event: HookEvent
    handler: Handler
    order: int
    name: str
    seq: int = field(default=0)


class HookBus:
    def __init__(self, clock: Callable[[], float] = time.perf_counter) -> None:
        self._registrations: dict[HookEvent, list[_Registration]] = {}
        self._clock = clock
        self._seq = 0

    def on(
        self, event: HookEvent, handler: Handler, *, order: int = 100, name: str = ""
    ) -> Callable[[], None]:
        """Run ``handler`` for ``event``, lower ``order`` first (registration order breaks ties).
        Returns a function that removes it again."""
        self._seq += 1
        reg = _Registration(
            event, handler, order, name or getattr(handler, "__qualname__", repr(handler)), self._seq
        )
        handlers = self._registrations.setdefault(event, [])
        handlers.append(reg)
        handlers.sort(key=lambda r: (r.order, r.seq))

        def remove() -> None:
            if reg in handlers:
                handlers.remove(reg)

        return remove

    def gate(self, event: HookEvent, payload: Any) -> Verdict:
        """Ask every handler of a gate event; the strictest verdict wins (deny > ask > allow).
        The first handler with the winning decision gives the reason."""
        if event not in GATES:  # pragma: no cover - programming error
            raise ValueError(f"{event} is not a gate")
        result = ALLOW
        for reg in list(self._registrations.get(event, ())):
            try:
                verdict = self._call(reg, payload)
            except Exception:
                log.exception("hook %s failed on %s; asking a member instead", reg.name, event)
                verdict = Verdict(Decision.ASK, "安全检查出错，需要你确认后再执行")
            if verdict is not None and _RANK[verdict.decision] > _RANK[result.decision]:
                result = verdict
        return result

    def emit(self, event: HookEvent, payload: Any) -> None:
        """Tell every handler of an observer event. A handler's failure is logged and skipped."""
        if event in GATES:  # pragma: no cover - programming error
            raise ValueError(f"{event} is a gate; use gate()")
        for reg in list(self._registrations.get(event, ())):
            try:
                self._call(reg, payload)
            except Exception:
                log.exception("hook %s failed on %s", reg.name, event)

    def _call(self, reg: _Registration, payload: Any) -> Verdict | None:
        started = self._clock()
        try:
            return reg.handler(payload)
        finally:
            elapsed = (self._clock() - started) * 1000
            if elapsed > SLOW_MS:
                log.warning(
                    "hook %s on %s took %d ms (keep hooks under %d ms)", reg.name, reg.event, elapsed, SLOW_MS
                )


bus = HookBus()
"""The process's bus. Modules register on it when they are imported, as with ``audit.subscribe``."""

on = bus.on
gate = bus.gate
emit = bus.emit
