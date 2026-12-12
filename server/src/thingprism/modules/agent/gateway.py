"""The one way a tool runs, whoever asks for it: an AI task (a conversation or a schedule) or an MCP
client (docs/ai-core.md §5.2).

``invoke`` finds the tool among those the member may use through this entry, validates the arguments,
asks the hooks (``thingprism.core.hooks``, ``pre_tool_use``), decides whether a member must approve the
call first, and runs it in a savepoint with the entry marked on every audit event it records
(``thingprism.core.invocation``), then tells the hooks how it went and how long it took. The task loop
and the MCP adapter only keep what comes back. In-app tasks and MCP see the same tools for the same
member and access; MCP adds ``get_approval`` to read the outcome of a call that waited.
"""

import enum
import json
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from thingprism.core import hooks
from thingprism.core.crypto import SecretBox
from thingprism.core.errors import AppError
from thingprism.core.invocation import Via, acting_via
from thingprism.integrations.web import Outbound
from thingprism.modules.workspace.service import WorkspaceContext

from .approvals import MCP_TOOLS
from .schemas import Approval, Risk
from .tools import TOOLS, Budget, Tool, ToolContext, parse, summarize

log = logging.getLogger(__name__)

ALL_RISKS = frozenset(Risk)


class Entry(enum.StrEnum):
    APP = "app"
    """A task a member started in ThingPrism."""
    SCHEDULE = "schedule"
    MCP = "mcp"


class Outcome(enum.StrEnum):
    DONE = "done"
    FAILED = "failed"
    WAITING = "waiting"
    """Not run: a member must approve it in ThingPrism first."""


def unavailable(name: str) -> str:
    """The same answer whether the tool does not exist or this caller may not use it."""
    return f"没有这个工具，或当前角色和授权不能使用：{name}"


@dataclass
class Call:
    session: Session
    actor: WorkspaceContext
    """Who the call runs as: the member who asked, or the member who approved it."""
    entry: Entry
    via: Via
    """Marked on every audit event the call records."""
    box: SecretBox
    outbound: Outbound
    embedded: bool
    key: str
    """Unique per call; makes publishing idempotent."""
    origin: str
    """Who wrote suggestions, as shown in the editor."""
    risks: frozenset[Risk] = ALL_RISKS
    """What the entry is authorized for: an MCP token's access; everything for AI tasks."""
    approval: Approval = Approval.PUBLISH
    requester: WorkspaceContext | None = None
    """Who asked, when another member approved the call and it runs as them: both must be allowed."""
    approved: bool = False
    timezone: str = "Asia/Shanghai"
    budget: Budget | None = None
    """What the task has used so far; the call adds to it."""
    task_id: uuid.UUID | None = None
    """The task the call is kept in, for the hooks."""


@dataclass
class Result:
    outcome: Outcome
    tool: Tool | None = None
    output: dict[str, Any] | None = None
    error: str | None = None
    summary: str = ""
    """For a call that waits: what it will do, in words, for the approval card."""
    denied: bool = False
    """A hook refused the call; ``error`` says why."""
    duration_ms: int | None = None
    """How long the tool ran, for a call that ran."""


def available(
    ctx: WorkspaceContext, *, risks: frozenset[Risk] = ALL_RISKS, entry: Entry = Entry.APP
) -> list[Tool]:
    """The tools ``ctx`` may call through ``entry`` within ``risks``, in a stable order: within the
    member's role and the workspace's features. The only place a tool is filtered by who calls it."""
    tools = list(TOOLS.values())
    if entry == Entry.MCP:
        tools += MCP_TOOLS.values()
    return [t for t in tools if t.risk in risks and t.allowed(ctx)]


def find(name: str, ctx: WorkspaceContext, *, risks: frozenset[Risk], entry: Entry) -> Tool | None:
    return next((t for t in available(ctx, risks=risks, entry=entry) if t.name == name), None)


def needs_approval(tool: Tool, approval: Approval) -> bool:
    """Publishing always waits for a member; other changes only when the task asks for it."""
    if tool.risk == Risk.PUBLISH:
        return True
    return tool.risk == Risk.WRITE and approval == Approval.WRITE


def jsonable(output: dict[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(output, ensure_ascii=False, default=str))


def invoke(call: Call, name: str, arguments: dict[str, Any] | None) -> Result:
    """Run one tool call, or say why not. Errors come back in the result, never as exceptions."""
    tool = find(name, call.actor, risks=call.risks, entry=call.entry)
    if tool is None or (
        call.requester is not None and find(name, call.requester, risks=call.risks, entry=call.entry) is None
    ):
        return Result(Outcome.FAILED, tool, error=unavailable(name))
    t = ToolContext(
        call.session,
        call.actor,
        call.box,
        call.outbound,
        call.embedded,
        timezone=call.timezone,
        key=call.key,
        budget=call.budget,
        origin=call.origin,
    )
    try:
        args = parse(tool, arguments)
    except AppError as exc:
        return Result(Outcome.FAILED, tool, error=exc.message)
    use = hooks.ToolUse(
        workspace_id=call.actor.workspace_id,
        user_id=call.actor.user.id,
        tool=tool.name,
        risk=tool.risk.value,
        arguments=arguments or {},
        via=call.via,
        task_id=call.task_id,
    )
    # Asked again when an approved call runs: a deny still wins, an ask is already answered.
    verdict = hooks.gate(hooks.HookEvent.PRE_TOOL_USE, use)
    if verdict.decision is hooks.Decision.DENY:
        return Result(Outcome.FAILED, tool, error=verdict.reason or "工作区规则不允许这个操作", denied=True)
    ask = verdict.decision is hooks.Decision.ASK
    if not call.approved and (ask or needs_approval(tool, call.approval)):
        summary = summarize(tool, t, args)
        if ask and verdict.reason:
            summary = f"{summary}（{verdict.reason}）"
        return Result(Outcome.WAITING, tool, summary=summary[:500])
    started = time.perf_counter()
    try:
        with acting_via(call.via), call.session.begin_nested():
            output = tool.run(t, args)
    except Exception as exc:
        if isinstance(exc, AppError):
            message = exc.message
        else:
            log.exception("agent tool %s failed", tool.name)
            message = "执行时出现意外错误"
        elapsed = _since(started)
        hooks.emit(hooks.HookEvent.POST_TOOL_USE_FAILURE, hooks.ToolOutcome(use, elapsed, message))
        return Result(Outcome.FAILED, tool, error=message, duration_ms=elapsed)
    elapsed = _since(started)
    hooks.emit(hooks.HookEvent.POST_TOOL_USE, hooks.ToolOutcome(use, elapsed))
    return Result(Outcome.DONE, tool, output=jsonable(output), duration_ms=elapsed)


def _since(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
