"""AI tasks: a member gives a goal, the agent works on it with ThingPrism's own tools (``capabilities/``),
and stops for a member's approval before anything that acts on a platform.

A task is a small state machine kept in the database, so it survives restarts:

    queued ──claim──▶ running ──(tool waits)──▶ waiting ──decide──▶ queued …
                         │
                         └──(model answers in text)──▶ done / failed / stopped

``runner.py`` claims queued tasks and calls ``advance`` until the task waits or ends. Each call
either runs one pending tool call or asks the model for the next step. Tool calls run through
``gateway.invoke``, the same path MCP clients take (``mcp_call``).
"""

import logging
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict, Forbidden, NotFound
from thingprism.core.ids import uuid7
from thingprism.core.invocation import Via, ViaKind
from thingprism.integrations.llm import Endpoint
from thingprism.integrations.llm.tools import Answer, ToolSpec, Usage
from thingprism.integrations.web import Outbound
from thingprism.modules.ai import service as ai
from thingprism.modules.identity import service as identity
from thingprism.modules.notifications import service as notifications
from thingprism.modules.notifications.schemas import Category
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import ROLE_LABELS, ROLE_RANK, Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext

from . import gateway
from . import templates as builtin
from .capabilities import TOOLS, Budget, Tool, as_text
from .gateway import Entry, Outcome
from .models import AgentSchedule, AgentStep, AgentTask
from .schemas import (
    ACTIVE,
    RISK_LABELS,
    TASK_STATUS_LABELS,
    Approval,
    Decision,
    FollowUp,
    Mention,
    Repeat,
    Risk,
    ScheduleIn,
    ScheduleOut,
    StepKind,
    StepOut,
    StepStatus,
    TaskCreate,
    TaskDetail,
    TaskPage,
    TaskSource,
    TaskStatus,
    TaskSummary,
    TaskUsage,
    TemplateOut,
    ToolInfo,
    ToolResult,
)

log = logging.getLogger(__name__)

MAX_TOOL_CALLS = 40
"""Tool calls one task may make (over all its follow-ups) before it is stopped."""
MAX_FAILURES_IN_A_ROW = 5
"""Tool calls failing one after another stop the task: something is wrong that a member should see."""
MAX_RUNNING_PER_WORKSPACE = 2
STALE_AFTER = timedelta(minutes=5)
"""A running task without a heartbeat this long lost its worker (the server stopped)."""
RECENT_RESULTS = 8
"""Tool results the model sees in full; older ones are shortened to keep requests small."""
TEMPERATURE = 0.2


class TaskNotFound(NotFound):
    code = "agent_task_not_found"


# ---------------------------------------------------------------- catalog


def templates() -> list[TemplateOut]:
    return list(builtin.TEMPLATES.values())


def tool_infos(ctx: WorkspaceContext | None = None) -> list[ToolInfo]:
    return [
        ToolInfo(
            name=t.name,
            title=t.title,
            description=t.description,
            risk=t.risk,
            risk_label=RISK_LABELS[t.risk],
            min_role=t.min_role,
            parameters=t.schema(),
        )
        for t in TOOLS.values()
        if ctx is None or t.feature is None or t.feature in ctx.features
    ]


def output_text(output: dict[str, Any]) -> str:
    """A tool's output as text for a client that reads text."""
    return as_text(output, 20_000)


# ---------------------------------------------------------------- MCP

MCP_TIMEZONE = "Asia/Shanghai"
MCP_DAY = timezone(timedelta(hours=8), MCP_TIMEZONE)
"""The calendar an MCP client's record is kept by: one task per token and day. China keeps UTC+8 all
year, so a fixed offset is exact and needs no time-zone database at import."""


def mcp_tools(ctx: WorkspaceContext, risks: Iterable[Risk]) -> list[Tool]:
    """What an MCP client may call with a token of this access: the tools AI tasks get, and
    ``get_approval``."""
    return gateway.available(ctx, risks=frozenset(risks), entry=Entry.MCP)


def _mcp_task(session: Session, ctx: WorkspaceContext, token_id: uuid.UUID, label: str) -> AgentTask:
    """Today's record of what one token changed, created on its first change of the day."""
    now = utcnow()
    today = now.astimezone(MCP_DAY).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)
    task = session.scalar(
        select(AgentTask)
        .where(
            AgentTask.workspace_id == ctx.workspace_id,
            AgentTask.created_by == ctx.user.id,
            AgentTask.source == TaskSource.MCP.value,
            AgentTask.source_ref == token_id,
            AgentTask.created_at >= today,
        )
        .order_by(AgentTask.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    if task is None:
        task = AgentTask(
            workspace_id=ctx.workspace_id,
            created_by=ctx.user.id,
            source=TaskSource.MCP.value,
            source_ref=token_id,
            title=label[:120],
            goal="",
            approval=Approval.PUBLISH.value,
            timezone=MCP_TIMEZONE,
            status=TaskStatus.DONE.value,
            transcript=[],
            started_at=now,
            finished_at=now,
        )
        session.add(task)
        session.flush()
    return task


def mcp_call(
    session: Session,
    ctx: WorkspaceContext,
    name: str,
    arguments: dict[str, Any] | None,
    *,
    risks: Iterable[Risk],
    token_id: uuid.UUID,
    token_name: str,
    box: SecretBox,
    outbound: Outbound,
    embedded: bool,
    site: str = "",
) -> ToolResult:
    """Run one tool for an MCP client as ``ctx``, through the gateway. A call that changes something is
    kept as a step of the token's record for the day, so the member sees it under AI 任务; a publishing
    call waits there until a member approves it in ThingPrism, and the client reads the outcome with
    ``get_approval``. A read waits there too when a hook asks for a member's approval. Errors come back
    as text, not exceptions."""
    label = f"MCP · {token_name}"
    call = gateway.Call(
        session,
        ctx,
        Entry.MCP,
        Via(ViaKind.MCP, token_id, label[:120]),
        box,
        outbound,
        embedded,
        key=f"mcp:{uuid.uuid4()}",
        origin=label[:80],
        risks=frozenset(risks),
        approval=Approval.PUBLISH,
    )
    tool = gateway.find(name, ctx, risks=call.risks, entry=Entry.MCP)
    if tool is None or tool.risk == Risk.READ:
        result = gateway.invoke(call, name, arguments)
        if result.outcome == Outcome.WAITING and tool is not None:
            task, step = _mcp_step(session, ctx, token_id, label, tool, arguments)
            return _mcp_waiting(session, task, step, result.summary, label, site)
        if result.outcome != Outcome.DONE:
            return ToolResult(ok=False, error=result.error)
        output = result.output or {}
        if site and str(output.get("link", "")).startswith("/") and name == "get_approval":
            output["url"] = site + output["link"]
        return ToolResult(ok=True, output=output)
    task, step = _mcp_step(session, ctx, token_id, label, tool, arguments)
    call.key = str(step.id)
    call.task_id = task.id
    result = gateway.invoke(call, name, arguments)
    if result.outcome == Outcome.WAITING:
        return _mcp_waiting(session, task, step, result.summary, label, site)
    now = utcnow()
    step.answered = True
    step.finished_at = now
    step.duration_ms = result.duration_ms
    if result.outcome == Outcome.DONE:
        step.status = StepStatus.DONE.value
        step.output = result.output
    else:
        step.status = StepStatus.FAILED.value
        step.error = (result.error or "")[:500]
    if not _waiting_counts(session, [task.id]):
        task.status = TaskStatus.DONE.value
        task.finished_at = now
    session.flush()
    if result.outcome != Outcome.DONE:
        return ToolResult(ok=False, error=result.error)
    return ToolResult(ok=True, output=result.output)


def _mcp_step(
    session: Session,
    ctx: WorkspaceContext,
    token_id: uuid.UUID,
    label: str,
    tool: Tool,
    arguments: dict[str, Any] | None,
) -> tuple[AgentTask, AgentStep]:
    """Keep an MCP client's call in the token's record for the day."""
    task = _mcp_task(session, ctx, token_id, label)
    step = AgentStep(
        workspace_id=task.workspace_id,
        task_id=task.id,
        seq=_next_seq(session, task),
        kind=StepKind.TOOL.value,
        tool=tool.name,
        arguments=arguments,
        risk=tool.risk.value,
        summary=tool.title,
        status=StepStatus.QUEUED.value,
        answered=False,
    )
    session.add(step)
    session.flush()
    step.call_id = str(step.id)
    task.tool_calls += 1
    task.updated_at = utcnow()
    return task, step


def _mcp_waiting(
    session: Session, task: AgentTask, step: AgentStep, summary: str, label: str, site: str
) -> ToolResult:
    """The call waits in the record until a member approves it; the client reads how it went with
    ``get_approval``."""
    step.summary = summary
    step.status = StepStatus.WAITING.value
    task.status = TaskStatus.WAITING.value
    task.finished_at = None
    link = _link(task)
    notifications.notify(
        session,
        task.workspace_id,
        [task.created_by],
        Category.AGENT_APPROVAL,
        title=f"「{label}」有操作等你确认",
        detail=step.summary,
        link=link,
        ref_id=task.id,
    )
    session.flush()
    return ToolResult(
        ok=True,
        output={
            "status": "waiting_approval",
            "step_id": str(step.id),
            "summary": step.summary,
            "message": (
                "这个操作要成员在 ThingPrism 里确认后才会执行，现在还没有执行。"
                "请把确认页面（url）告诉用户，用户确认后，用 get_approval 和 step_id 查看结果。"
                "不要换个方式重试。"
            ),
            "link": link,
            "url": site + link if site else None,
        },
    )


# ---------------------------------------------------------------- tasks: reading


def _can_see_all(ctx: WorkspaceContext) -> bool:
    return ROLE_RANK[ctx.role] >= ROLE_RANK[Role.ADMIN]


def _task(session: Session, ctx: WorkspaceContext, task_id: uuid.UUID, *, lock: bool = False) -> AgentTask:
    query = select(AgentTask).where(AgentTask.id == task_id, AgentTask.workspace_id == ctx.workspace_id)
    task = session.scalar(query.with_for_update() if lock else query)
    if task is None or not (task.created_by == ctx.user.id or _can_see_all(ctx)):
        raise TaskNotFound("AI 任务不存在")
    return task


def _waiting_counts(session: Session, task_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not task_ids:
        return {}
    rows = session.execute(
        select(AgentStep.task_id, func.count())
        .where(AgentStep.task_id.in_(task_ids), AgentStep.status == StepStatus.WAITING.value)
        .group_by(AgentStep.task_id)
    ).all()
    return {task_id: count for task_id, count in rows}


def _summaries(session: Session, tasks: list[AgentTask]) -> list[TaskSummary]:
    names = identity.display_names(session, {t.created_by for t in tasks})
    waiting = _waiting_counts(session, [t.id for t in tasks])
    schedule_ids = {t.schedule_id for t in tasks if t.schedule_id}
    schedules = (
        dict(
            session.execute(
                select(AgentSchedule.id, AgentSchedule.name).where(AgentSchedule.id.in_(schedule_ids))
            ).all()
        )
        if schedule_ids
        else {}
    )
    return [
        TaskSummary(
            id=t.id,
            title=t.title,
            status=TaskStatus(t.status),
            status_label=TASK_STATUS_LABELS[TaskStatus(t.status)],
            template=t.template,
            approval=Approval(t.approval),
            source=TaskSource(t.source),
            schedule_id=t.schedule_id,
            schedule_name=schedules.get(t.schedule_id) if t.schedule_id else None,
            created_by=t.created_by,
            created_by_name=names.get(t.created_by, ""),
            provider_name=t.provider_name,
            model=t.model,
            tool_calls=t.tool_calls,
            waiting=waiting.get(t.id, 0),
            error_message=t.error_message,
            created_at=t.created_at,
            updated_at=t.updated_at,
            finished_at=t.finished_at,
        )
        for t in tasks
    ]


def list_tasks(
    session: Session,
    ctx: WorkspaceContext,
    *,
    mine: bool = True,
    status: list[TaskStatus] | None = None,
    schedule_id: uuid.UUID | None = None,
    limit: int = 30,
    offset: int = 0,
) -> TaskPage:
    query = select(AgentTask).where(AgentTask.workspace_id == ctx.workspace_id)
    if mine or not _can_see_all(ctx):
        query = query.where(AgentTask.created_by == ctx.user.id)
    if status:
        query = query.where(AgentTask.status.in_([s.value for s in status]))
    if schedule_id:
        query = query.where(AgentTask.schedule_id == schedule_id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    tasks = list(session.scalars(query.order_by(AgentTask.created_at.desc()).limit(limit).offset(offset)))
    return TaskPage(items=_summaries(session, tasks), total=total)


def _can_decide(ctx: WorkspaceContext, task: AgentTask) -> bool:
    return task.created_by == ctx.user.id or _can_see_all(ctx)


def get_task(session: Session, ctx: WorkspaceContext, task_id: uuid.UUID) -> TaskDetail:
    task = _task(session, ctx, task_id)
    steps = list(
        session.scalars(select(AgentStep).where(AgentStep.task_id == task.id).order_by(AgentStep.seq))
    )
    names = identity.display_names(session, {s.decided_by for s in steps if s.decided_by})
    summary = _summaries(session, [task])[0]
    return TaskDetail(
        **summary.model_dump(),
        goal=task.goal,
        mentions=[Mention.model_validate(m) for m in task.mentions or []],
        result=task.result,
        stop_requested=task.stop_requested,
        can_decide=_can_decide(ctx, task),
        usage=_usage_out(task.usage),
        steps=[
            StepOut(
                id=s.id,
                seq=s.seq,
                kind=StepKind(s.kind),
                text=s.text,
                tool=s.tool,
                tool_title=TOOLS[s.tool].title if s.tool in TOOLS else s.tool,
                risk=Risk(s.risk) if s.risk else None,
                arguments=s.arguments,
                summary=s.summary,
                status=StepStatus(s.status),
                output=s.output,
                error=s.error,
                decided_by_name=names.get(s.decided_by) if s.decided_by else None,
                decided_at=s.decided_at,
                note=s.note,
                created_at=s.created_at,
                finished_at=s.finished_at,
                duration_ms=s.duration_ms,
            )
            for s in steps
            if s.kind != StepKind.MODEL.value
        ],
    )


def _usage_out(usage: dict[str, int] | None) -> TaskUsage | None:
    if not usage:
        return None
    return TaskUsage(
        model_calls=usage.get("model_calls", 0),
        input_tokens=usage.get("input_tokens", 0),
        output_tokens=usage.get("output_tokens", 0),
        cached_input_tokens=usage.get("cached_input_tokens", 0),
        reasoning_tokens=usage.get("reasoning_tokens", 0),
    )


def waiting_total(session: Session, ctx: WorkspaceContext) -> int:
    """Steps waiting for this member (their own tasks; admins: everyone's)."""
    query = (
        select(func.count())
        .select_from(AgentStep)
        .join(AgentTask, AgentTask.id == AgentStep.task_id)
        .where(AgentTask.workspace_id == ctx.workspace_id, AgentStep.status == StepStatus.WAITING.value)
    )
    if not _can_see_all(ctx):
        query = query.where(AgentTask.created_by == ctx.user.id)
    return session.scalar(query) or 0


# ---------------------------------------------------------------- tasks: changing


def _title(goal: str) -> str:
    line = " ".join(goal.split())
    return line if len(line) <= 60 else line[:59] + "…"


def _opening(goal: str, mentions: list[Mention]) -> str:
    if not mentions:
        return goal
    kinds = {"work": "作品", "variant": "平台稿", "account": "账号"}
    lines = [f"- {kinds[m.type]}「{m.label}」（{m.type}_id: {m.id}）" for m in mentions]
    return goal + "\n\n我提到的对象：\n" + "\n".join(lines)


def _new_task(
    session: Session,
    ctx: WorkspaceContext,
    box: SecretBox,
    *,
    goal: str,
    title: str,
    template: str | None,
    mentions: list[Mention],
    approval: Approval,
    timezone: str,
    provider_id: uuid.UUID | None,
    model: str | None,
    request_id: uuid.UUID | None = None,
    schedule_id: uuid.UUID | None = None,
) -> AgentTask:
    chosen = ai.agent_model(session, ctx, box, provider_id, model)
    task = AgentTask(
        workspace_id=ctx.workspace_id,
        created_by=ctx.user.id,
        request_id=request_id,
        source=(TaskSource.SCHEDULE if schedule_id else TaskSource.APP).value,
        schedule_id=schedule_id,
        title=title,
        goal=goal,
        template=template if template in builtin.TEMPLATES else None,
        mentions=[m.model_dump(mode="json") for m in mentions],
        approval=approval.value,
        timezone=timezone,
        provider_id=chosen.provider_id,
        provider_name=chosen.provider_name,
        model=chosen.model,
        status=TaskStatus.QUEUED.value,
        transcript=[{"role": "user", "content": _opening(goal, mentions)}],
    )
    session.add(task)
    session.flush()
    session.add(
        AgentStep(workspace_id=ctx.workspace_id, task_id=task.id, seq=1, kind=StepKind.USER.value, text=goal)
    )
    session.flush()
    return task


def create_task(session: Session, ctx: WorkspaceContext, data: TaskCreate, box: SecretBox) -> TaskDetail:
    """Queue a task. The same ``request_id`` returns the task it created before."""
    existing = session.scalar(
        select(AgentTask).where(
            AgentTask.workspace_id == ctx.workspace_id, AgentTask.request_id == data.request_id
        )
    )
    if existing is not None:
        return get_task(session, ctx, existing.id)
    try:
        with session.begin_nested():
            task = _new_task(
                session,
                ctx,
                box,
                goal=data.goal.strip(),
                title=_title(data.goal),
                template=data.template,
                mentions=data.mentions,
                approval=data.approval,
                timezone=data.timezone,
                provider_id=data.provider_id,
                model=data.model,
                request_id=data.request_id,
            )
    except IntegrityError:
        task = session.scalar(
            select(AgentTask).where(
                AgentTask.workspace_id == ctx.workspace_id, AgentTask.request_id == data.request_id
            )
        )
        if task is None:  # pragma: no cover
            raise
    return get_task(session, ctx, task.id)


def _append(task: AgentTask, *turns: dict[str, Any]) -> None:
    # JSON columns do not track changes inside the list: assign a new one.
    task.transcript = [*(task.transcript or []), *turns]


def _next_seq(session: Session, task: AgentTask) -> int:
    return (session.scalar(select(func.max(AgentStep.seq)).where(AgentStep.task_id == task.id)) or 0) + 1


def _pending(session: Session, task: AgentTask) -> list[AgentStep]:
    return list(
        session.scalars(
            select(AgentStep)
            .where(
                AgentStep.task_id == task.id,
                AgentStep.kind == StepKind.TOOL.value,
                AgentStep.answered.is_(False),
            )
            .order_by(AgentStep.seq)
        )
    )


def _answer_step(task: AgentTask, step: AgentStep, status: StepStatus, content: str, *, error: bool) -> None:
    step.status = status.value
    step.answered = True
    step.finished_at = utcnow()
    if task.source == TaskSource.MCP.value:
        return  # no model reads an MCP record
    _append(
        task,
        {
            "role": "tool",
            "tool_call_id": step.call_id,
            "name": step.tool,
            "content": content,
            "is_error": error,
        },
    )


def _end(task: AgentTask, status: TaskStatus, *, code: str | None = None, message: str | None = None) -> None:
    now = utcnow()
    task.status = status.value
    task.error_code = code
    task.error_message = message
    task.finished_at = now
    task.updated_at = now
    task.stop_requested = False


def _cancel_pending(session: Session, task: AgentTask, reason: str) -> None:
    """Steps that will not run get a result, so the conversation with the model stays well formed."""
    for step in _pending(session, task):
        _answer_step(task, step, StepStatus.CANCELLED, reason, error=True)


def stop_task(session: Session, ctx: WorkspaceContext, task_id: uuid.UUID) -> TaskDetail:
    task = _task(session, ctx, task_id, lock=True)
    if task.status in (TaskStatus.QUEUED.value, TaskStatus.WAITING.value):
        _cancel_pending(session, task, "成员停止了任务，这一步没有执行")
        _end(task, TaskStatus.STOPPED, message="已停止")
    elif task.status == TaskStatus.RUNNING.value:
        task.stop_requested = True  # the worker stops after the current step
        task.updated_at = utcnow()
    session.flush()
    return get_task(session, ctx, task.id)


def follow_up(session: Session, ctx: WorkspaceContext, task_id: uuid.UUID, data: FollowUp) -> TaskDetail:
    """Continue a finished task with another instruction; the agent keeps what it saw and did."""
    task = _task(session, ctx, task_id, lock=True)
    if task.created_by != ctx.user.id:
        raise Forbidden("只有发起人可以继续这个任务")
    if task.source == TaskSource.MCP.value:
        raise Conflict("这是 MCP 客户端的操作记录，请在客户端里继续", code="agent_task_mcp")
    if TaskStatus(task.status) in ACTIVE:
        raise Conflict("任务还在进行，等它结束或停止后再追加要求", code="agent_task_busy")
    _append(task, {"role": "user", "content": data.text.strip()})
    session.add(
        AgentStep(
            workspace_id=task.workspace_id,
            task_id=task.id,
            seq=_next_seq(session, task),
            kind=StepKind.USER.value,
            text=data.text.strip(),
        )
    )
    task.status = TaskStatus.QUEUED.value
    task.result = ""
    task.error_code = task.error_message = None
    task.finished_at = None
    task.updated_at = utcnow()
    session.flush()
    return get_task(session, ctx, task.id)


def decide(
    session: Session,
    ctx: WorkspaceContext,
    task_id: uuid.UUID,
    step_id: uuid.UUID,
    data: Decision,
    deps: "Deps",
) -> TaskDetail:
    """Approve or decline a waiting step. Approved steps run as the member who approved them: in an AI
    task when the runner picks the task up again, in an MCP record right away."""
    task = _task(session, ctx, task_id, lock=True)
    step = session.get(AgentStep, step_id)
    if step is None or step.task_id != task.id:
        raise NotFound("步骤不存在", code="agent_step_not_found")
    if step.status != StepStatus.WAITING.value or task.status != TaskStatus.WAITING.value:
        raise Conflict("这一步已经处理过了", code="agent_step_decided")
    if not _can_decide(ctx, task):
        raise Forbidden("只有发起人或管理员可以确认")
    tool = TOOLS.get(step.tool or "")
    if data.approve and tool is not None and (refusal := tool.refusal(ctx)):
        raise Forbidden(refusal)
    step.status = (StepStatus.APPROVED if data.approve else StepStatus.DECLINED).value
    step.decided_by = ctx.user.id
    step.decided_at = utcnow()
    step.note = data.note.strip() or None
    task.updated_at = utcnow()
    if task.source == TaskSource.MCP.value:
        _decide_mcp(session, ctx, task, step, deps)
    else:
        task.status = TaskStatus.QUEUED.value
    session.flush()
    return get_task(session, ctx, task.id)


def _decide_mcp(
    session: Session, ctx: WorkspaceContext, task: AgentTask, step: AgentStep, deps: "Deps"
) -> None:
    """No runner works on an MCP record: an approved call runs now, once, as the member who approved it;
    the client reads the outcome with ``get_approval``."""
    if step.status == StepStatus.DECLINED.value:
        step.status = StepStatus.REJECTED.value
    else:
        call = _call(session, task, step, deps, actor=ctx, approved=True)
        result = gateway.invoke(call, step.tool or "", step.arguments)
        step.duration_ms = result.duration_ms
        if result.outcome == Outcome.DONE:
            step.status = StepStatus.DONE.value
            step.output = result.output
        else:
            step.status = StepStatus.FAILED.value
            step.error = (result.error or "")[:500]
    step.answered = True
    step.finished_at = utcnow()
    session.flush()
    if not _waiting_counts(session, [task.id]):
        task.status = TaskStatus.DONE.value
        task.finished_at = utcnow()


def delete_task(session: Session, ctx: WorkspaceContext, task_id: uuid.UUID) -> None:
    task = _task(session, ctx, task_id, lock=True)
    if TaskStatus(task.status) in ACTIVE:
        raise Conflict("先停止任务再删除", code="agent_task_busy")
    session.delete(task)
    session.flush()


# ---------------------------------------------------------------- running


@dataclass
class Deps:
    box: SecretBox
    outbound: Outbound
    embedded: bool


@dataclass
class ModelRequest:
    """Everything a worker needs to ask the model, gathered inside a transaction and used outside it."""

    endpoint: Endpoint
    messages: list[dict[str, Any]]
    tools: list[ToolSpec]


def recover(session: Session) -> int:
    """When this process takes over the scheduled work (at startup, or from a replica that stopped),
    no worker is alive: running tasks go back to the queue (their last finished step is saved; a
    model request in flight is simply made again)."""
    result = session.execute(
        update(AgentTask)
        .where(AgentTask.status == TaskStatus.RUNNING.value)
        .values(status=TaskStatus.QUEUED.value)
    )
    return result.rowcount  # type: ignore[attr-defined]


def requeue_stale(session: Session, now: datetime, busy: Iterable[uuid.UUID]) -> int:
    query = update(AgentTask).where(
        AgentTask.status == TaskStatus.RUNNING.value, AgentTask.heartbeat_at < now - STALE_AFTER
    )
    busy = list(busy)
    if busy:
        query = query.where(AgentTask.id.not_in(busy))
    result = session.execute(query.values(status=TaskStatus.QUEUED.value))
    return result.rowcount  # type: ignore[attr-defined]


def claim(session: Session, now: datetime, limit: int) -> list[uuid.UUID]:
    """Take queued tasks, oldest first, at most ``MAX_RUNNING_PER_WORKSPACE`` per workspace."""
    if limit <= 0:
        return []
    running: dict[uuid.UUID, int] = dict(
        session.execute(
            select(AgentTask.workspace_id, func.count())
            .where(AgentTask.status == TaskStatus.RUNNING.value)
            .group_by(AgentTask.workspace_id)
        ).all()
    )
    picked: list[uuid.UUID] = []
    queued = session.execute(
        select(AgentTask.id, AgentTask.workspace_id)
        .where(AgentTask.status == TaskStatus.QUEUED.value)
        .order_by(AgentTask.updated_at)
        .limit(50)
    ).all()
    for task_id, ws in queued:
        if running.get(ws, 0) >= MAX_RUNNING_PER_WORKSPACE:
            continue
        result = session.execute(
            update(AgentTask)
            .where(AgentTask.id == task_id, AgentTask.status == TaskStatus.QUEUED.value)
            .values(
                status=TaskStatus.RUNNING.value,
                heartbeat_at=now,
                started_at=func.coalesce(AgentTask.started_at, now),
            )
        )
        if result.rowcount == 1:  # type: ignore[attr-defined]
            picked.append(task_id)
            running[ws] = running.get(ws, 0) + 1
            if len(picked) >= limit:
                break
    return picked


def _actor(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> WorkspaceContext:
    role = workspace.role_of(session, workspace_id, user_id)
    users = identity.users_by_id(session, [user_id])
    if role is None or user_id not in users:
        raise Forbidden("发起人已不是这个工作区的成员", code="agent_actor_gone")
    return workspace.context(session, workspace_id, users[user_id], role)


def _failures_in_a_row(session: Session, task: AgentTask) -> int:
    statuses = session.scalars(
        select(AgentStep.status)
        .where(
            AgentStep.task_id == task.id, AgentStep.kind == StepKind.TOOL.value, AgentStep.answered.is_(True)
        )
        .order_by(AgentStep.seq.desc())
        .limit(MAX_FAILURES_IN_A_ROW)
    ).all()
    count = 0
    for status in statuses:
        if status != StepStatus.FAILED.value:
            break
        count += 1
    return count


def _link(task: AgentTask) -> str:
    return f"/w/{task.workspace_id}/agent/{task.id}"


def _via(task: AgentTask) -> Via:
    """How the audit log names what a task's tool calls change."""
    if task.source == TaskSource.MCP.value:
        return Via(ViaKind.MCP, task.source_ref, task.title)
    if task.source == TaskSource.SCHEDULE.value:
        return Via(ViaKind.SCHEDULE, task.schedule_id, f"定时任务 · {task.title}"[:120])
    return Via(ViaKind.AGENT, task.id, f"AI 助手 · {task.title}"[:120])


def _call(
    session: Session,
    task: AgentTask,
    step: AgentStep,
    deps: Deps,
    *,
    actor: WorkspaceContext,
    approved: bool,
    requester: WorkspaceContext | None = None,
) -> gateway.Call:
    if requester is None and actor.user.id != task.created_by:
        requester = _actor(session, task.workspace_id, task.created_by)
    mcp = task.source == TaskSource.MCP.value
    return gateway.Call(
        session,
        actor,
        Entry(task.source),
        _via(task),
        deps.box,
        deps.outbound,
        deps.embedded,
        key=str(step.id),
        origin=task.title[:80] if mcp else "AI 任务",
        approval=Approval(task.approval),
        requester=requester if requester is not None and requester.user.id != actor.user.id else None,
        approved=approved,
        timezone=task.timezone,
        budget=None if mcp else Budget(published=task.published),
        task_id=task.id,
    )


def _run_step(session: Session, task: AgentTask, step: AgentStep, deps: Deps) -> bool:
    """Handle one pending tool call. Returns False when the task now waits for a member."""
    if step.status == StepStatus.DECLINED.value:
        note = f"：{step.note}" if step.note else ""
        _answer_step(
            task, step, StepStatus.REJECTED, f"成员拒绝了这个操作{note}。不要换个方式重试。", error=True
        )
        return True
    creator = _actor(session, task.workspace_id, task.created_by)
    approved = step.status == StepStatus.APPROVED.value
    actor = _actor(session, task.workspace_id, step.decided_by) if approved and step.decided_by else creator
    call = _call(session, task, step, deps, actor=actor, approved=approved, requester=creator)
    result = gateway.invoke(call, step.tool or "", step.arguments)
    step.duration_ms = result.duration_ms
    if result.outcome == Outcome.WAITING:
        step.summary = result.summary
        step.status = StepStatus.WAITING.value
        task.status = TaskStatus.WAITING.value
        task.updated_at = utcnow()
        notifications.notify(
            session,
            task.workspace_id,
            [task.created_by],
            Category.AGENT_APPROVAL,
            title=f"AI 任务「{task.title}」等你确认",
            detail=step.summary,
            link=_link(task),
            ref_id=task.id,
            level="warning",
        )
        return False
    if result.outcome == Outcome.FAILED:
        message = result.error or "执行时出现意外错误"
        step.error = message[:500]
        if result.denied:
            message = f"{message}。不要换个方式重试。"
        _answer_step(task, step, StepStatus.FAILED, message, error=True)
        return True
    task.published = call.budget.published if call.budget else task.published
    step.output = result.output
    limit = result.tool.limit if result.tool else 8_000
    _answer_step(task, step, StepStatus.DONE, as_text(result.output or {}, limit), error=False)
    return True


def _system_prompt(session: Session, task: AgentTask, ctx: WorkspaceContext) -> str:
    try:
        zone = ZoneInfo(task.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    now = utcnow().astimezone(zone)
    if task.approval == Approval.WRITE.value:
        approval = (
            "任何修改（新建作品、生成平台稿、写建议、检查登录、改标签）和发布都会先请成员确认，确认后才执行。"
        )
    else:
        approval = (
            "发布、重试、取消、改时间这类在平台上生效的操作会先请成员确认，确认后才执行；"
            "查看和 ThingPrism 内的修改直接执行。"
        )
    name = workspace.workspace_name(session, task.workspace_id)
    weekday = "一二三四五六日"[now.weekday()]
    lines = [
        f"你是 ThingPrism 的 AI 运营助手，替成员「{ctx.user.display_name}」（{ROLE_LABELS[ctx.role]}）"
        f"在工作区「{name}」里完成任务。",
        f"现在是 {now:%Y-%m-%d %H:%M}（{task.timezone}，星期{weekday}）。",
        "",
        "工作方式：",
        "- 只能通过提供的工具查看和操作 ThingPrism。先查看再行动；不要编造 ID、数据或结果。",
        "- 写作类结果（新作品正文、改写平台稿）会成为编辑器里的建议，成员采纳后才生效。",
        f"- {approval}",
        "- 被拒绝的操作不要换个方式重试；说明情况，继续其他部分或结束。",
        "- 工具出错时读错误信息：能自己修正参数就修正，需要成员处理的就记下来。",
        "- 只做成员要求的事。不登录平台、不采集平台数据、不尝试绕过平台的验证。",
        f"- 时间一律带时区，按 {task.timezone} 理解成员说的时间。",
        "",
        "完成后用中文写一份简短的报告：做了什么、结果如何、还需要成员做什么。"
        "提到作品、平台稿、账号或发布任务时，用工具结果里的 link 写成 Markdown 链接。",
    ]
    return "\n".join(lines)


def _for_model(transcript: list[dict[str, Any]]) -> list[dict[str, Any]]:
    results = [i for i, turn in enumerate(transcript) if turn.get("role") == "tool"]
    old = set(results[:-RECENT_RESULTS])
    out: list[dict[str, Any]] = []
    for i, turn in enumerate(transcript):
        if i in old and len(turn.get("content", "")) > 600:
            turn = {**turn, "content": turn["content"][:600] + "…（较早的结果，已缩短）"}
        out.append(turn)
    return out


def advance(session: Session, task_id: uuid.UUID, deps: Deps) -> ModelRequest | None:
    """Move a running task forward inside one transaction. Runs every pending tool call it can; returns
    what to ask the model when it needs the next step, or ``None`` when the task waits or ended."""
    task = session.get(AgentTask, task_id, with_for_update=True)
    if task is None or task.status != TaskStatus.RUNNING.value:
        return None
    task.heartbeat_at = utcnow()
    if task.stop_requested:
        _cancel_pending(session, task, "成员停止了任务，这一步没有执行")
        _end(task, TaskStatus.STOPPED, message="已停止")
        return None
    try:
        for step in _pending(session, task):
            if not _run_step(session, task, step, deps):
                return None
        if _failures_in_a_row(session, task) >= MAX_FAILURES_IN_A_ROW:
            _end(
                task,
                TaskStatus.FAILED,
                code="agent_failures",
                message=f"连续 {MAX_FAILURES_IN_A_ROW} 个操作出错，任务已停止，请看看出了什么问题",
            )
            _notify_end(session, task)
            return None
        if task.tool_calls >= MAX_TOOL_CALLS:
            _end(
                task,
                TaskStatus.FAILED,
                code="agent_too_many_steps",
                message=f"已经执行了 {MAX_TOOL_CALLS} 个操作，任务停在这里，避免无休止地运行",
            )
            _notify_end(session, task)
            return None
        creator = _actor(session, task.workspace_id, task.created_by)
        workspace.require_feature(creator, Feature.AI)
        if task.provider_id is None:
            raise Conflict("任务使用的模型已删除，请换一个模型重新发起", code="ai_provider_gone")
        endpoint = ai.agent_endpoint(session, creator, deps.box, task.provider_id, task.model)
    except AppError as exc:
        _cancel_pending(session, task, f"任务出错：{exc.message}")
        _end(task, TaskStatus.FAILED, code=exc.code, message=exc.message)
        _notify_end(session, task)
        return None
    return ModelRequest(
        endpoint=endpoint,
        messages=[
            {"role": "system", "content": _system_prompt(session, task, creator)},
            *_for_model(task.transcript or []),
        ],
        tools=[t.spec() for t in gateway.available(creator)],
    )


def record_answer(
    session: Session, task_id: uuid.UUID, answer: Answer, *, duration_ms: int | None = None
) -> bool:
    """Keep the model's answer. Returns True when the task has tool calls to run next.

    The request itself becomes a ``model`` step (model, tokens, time); the text and tool calls it
    produced are its children, so the steps form the run's trace."""
    task = session.get(AgentTask, task_id, with_for_update=True)
    if task is None or task.status != TaskStatus.RUNNING.value:
        return False
    now = utcnow()
    task.heartbeat_at = task.updated_at = now
    request_id = uuid7()
    seq = _next_seq(session, task)
    session.add(
        AgentStep(
            id=request_id,
            workspace_id=task.workspace_id,
            task_id=task.id,
            seq=seq,
            kind=StepKind.MODEL.value,
            model=task.model[:200] or None,
            usage=answer.usage.as_dict() if answer.usage else None,
            duration_ms=duration_ms,
            finished_at=now,
        )
    )
    _add_usage(task, answer.usage)
    if task.tool_calls + len(answer.calls) > MAX_TOOL_CALLS:
        # The turn is not kept: calls that get no results would break the conversation.
        _end(
            task,
            TaskStatus.FAILED,
            code="agent_too_many_steps",
            message=f"模型要执行的操作超过 {MAX_TOOL_CALLS} 个，任务停在这里，可以拆成几个小任务",
        )
        _notify_end(session, task)
        return False
    _append(
        task,
        {
            "role": "assistant",
            "content": answer.text,
            "tool_calls": [
                {"id": c.id, "name": c.name, "arguments": c.arguments or {}} for c in answer.calls
            ],
        },
    )
    seq += 1
    if answer.text.strip():
        session.add(
            AgentStep(
                workspace_id=task.workspace_id,
                task_id=task.id,
                parent_step_id=request_id,
                seq=seq,
                kind=(StepKind.THOUGHT if answer.calls else StepKind.ANSWER).value,
                text=answer.text.strip(),
            )
        )
        seq += 1
    if not answer.calls:
        task.result = answer.text.strip()
        _end(task, TaskStatus.DONE)
        if answer.stop == "max_tokens":
            task.error_message = "回复达到长度上限，可能没有写完"
        _notify_end(session, task)
        session.flush()
        return False
    for call in answer.calls:
        tool = TOOLS.get(call.name)
        session.add(
            AgentStep(
                workspace_id=task.workspace_id,
                task_id=task.id,
                parent_step_id=request_id,
                seq=seq,
                kind=StepKind.TOOL.value,
                tool=call.name[:60],
                call_id=call.id[:120],
                arguments=call.arguments,
                risk=tool.risk.value if tool else None,
                summary=tool.title if tool else call.name[:60],
                status=StepStatus.QUEUED.value,
                answered=False,
            )
        )
        seq += 1
        task.tool_calls += 1
    session.flush()
    return True


def _add_usage(task: AgentTask, usage: Usage | None) -> None:
    # JSON columns do not track changes inside the dict: assign a new one.
    totals = dict(task.usage or {})
    totals["model_calls"] = totals.get("model_calls", 0) + 1
    for key, value in (usage.as_dict() if usage else {}).items():
        totals[key] = totals.get(key, 0) + value
    task.usage = totals


def model_failed(session: Session, task_id: uuid.UUID, code: str, message: str) -> None:
    task = session.get(AgentTask, task_id, with_for_update=True)
    if task is None or task.status != TaskStatus.RUNNING.value:
        return
    _end(task, TaskStatus.FAILED, code=code, message=message)
    _notify_end(session, task)


def interrupted(session: Session, task_id: uuid.UUID) -> None:
    """The server is shutting down mid-task: leave it queued to continue after the restart."""
    session.execute(
        update(AgentTask)
        .where(AgentTask.id == task_id, AgentTask.status == TaskStatus.RUNNING.value)
        .values(status=TaskStatus.QUEUED.value)
    )


def _notify_end(session: Session, task: AgentTask) -> None:
    """Scheduled tasks run while nobody watches: tell their owner how it went."""
    if task.schedule_id is None:
        return
    ok = task.status == TaskStatus.DONE.value
    notifications.notify(
        session,
        task.workspace_id,
        [task.created_by],
        Category.AGENT_REPORT,
        title=f"定时任务「{task.title}」{'已完成' if ok else '没有完成'}",
        detail=(task.result if ok else task.error_message or "")[:400],
        link=_link(task),
        ref_id=task.id,
        level="success" if ok else "error",
    )


# ---------------------------------------------------------------- schedules


def next_run(repeat: Repeat, weekday: int, time: str, timezone: str, after: datetime) -> datetime:
    """The first matching time strictly after ``after``, in UTC."""
    try:
        zone = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    local = after.astimezone(zone)
    hour, minute = (int(x) for x in time.split(":"))
    for days in range(0, 9):
        day = (local + timedelta(days=days)).date()
        candidate = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)
        if candidate <= local:
            continue
        if repeat == Repeat.WEEKDAYS and day.weekday() >= 5:
            continue
        if repeat == Repeat.WEEKLY and day.weekday() != weekday:
            continue
        return candidate.astimezone(UTC)
    raise AssertionError("no run time within a week")  # pragma: no cover


def _schedule(session: Session, ctx: WorkspaceContext, schedule_id: uuid.UUID) -> AgentSchedule:
    row = session.get(AgentSchedule, schedule_id)
    if (
        row is None
        or row.workspace_id != ctx.workspace_id
        or not (row.created_by == ctx.user.id or _can_see_all(ctx))
    ):
        raise NotFound("定时任务不存在", code="agent_schedule_not_found")
    return row


def _schedule_outs(session: Session, rows: list[AgentSchedule]) -> list[ScheduleOut]:
    names = identity.display_names(session, {r.created_by for r in rows})
    last_ids = {r.last_task_id for r in rows if r.last_task_id}
    statuses = (
        dict(session.execute(select(AgentTask.id, AgentTask.status).where(AgentTask.id.in_(last_ids))).all())
        if last_ids
        else {}
    )
    return [
        ScheduleOut(
            id=r.id,
            name=r.name,
            goal=r.goal,
            template=r.template,
            mentions=[Mention.model_validate(m) for m in r.mentions or []],
            approval=Approval(r.approval),
            provider_id=r.provider_id,
            model=r.model,
            repeat=Repeat(r.repeat),
            weekday=r.weekday,
            time=r.time,
            timezone=r.timezone,
            enabled=r.enabled,
            next_run_at=r.next_run_at,
            last_run_at=r.last_run_at,
            last_task_id=r.last_task_id,
            last_task_status=TaskStatus(statuses[r.last_task_id])
            if r.last_task_id and r.last_task_id in statuses
            else None,
            created_by=r.created_by,
            created_by_name=names.get(r.created_by, ""),
            created_at=r.created_at,
        )
        for r in rows
    ]


def list_schedules(session: Session, ctx: WorkspaceContext) -> list[ScheduleOut]:
    query = select(AgentSchedule).where(AgentSchedule.workspace_id == ctx.workspace_id)
    if not _can_see_all(ctx):
        query = query.where(AgentSchedule.created_by == ctx.user.id)
    return _schedule_outs(session, list(session.scalars(query.order_by(AgentSchedule.created_at))))


def _apply_schedule(
    session: Session, ctx: WorkspaceContext, row: AgentSchedule, data: ScheduleIn, box: SecretBox
) -> None:
    ai.agent_model(session, ctx, box, data.provider_id, data.model)  # refuse a model that cannot be used
    row.name = data.name.strip()
    row.goal = data.goal.strip()
    row.template = data.template if data.template in builtin.TEMPLATES else None
    row.mentions = [m.model_dump(mode="json") for m in data.mentions]
    row.approval = data.approval.value
    row.provider_id = data.provider_id
    row.model = data.model
    row.repeat = data.repeat.value
    row.weekday = data.weekday
    row.time = data.time
    row.timezone = data.timezone
    row.enabled = data.enabled
    row.next_run_at = (
        next_run(data.repeat, data.weekday, data.time, data.timezone, utcnow()) if data.enabled else None
    )
    row.updated_at = utcnow()


def create_schedule(session: Session, ctx: WorkspaceContext, data: ScheduleIn, box: SecretBox) -> ScheduleOut:
    row = AgentSchedule(workspace_id=ctx.workspace_id, created_by=ctx.user.id)
    _apply_schedule(session, ctx, row, data, box)
    session.add(row)
    session.flush()
    return _schedule_outs(session, [row])[0]


def update_schedule(
    session: Session, ctx: WorkspaceContext, schedule_id: uuid.UUID, data: ScheduleIn, box: SecretBox
) -> ScheduleOut:
    row = _schedule(session, ctx, schedule_id)
    _apply_schedule(session, ctx, row, data, box)
    session.flush()
    return _schedule_outs(session, [row])[0]


def delete_schedule(session: Session, ctx: WorkspaceContext, schedule_id: uuid.UUID) -> None:
    row = _schedule(session, ctx, schedule_id)
    # Its tasks first, then the schedule: the order the runner takes them. A running task that is
    # updated twice in one transaction makes PostgreSQL check its schedule again; deleting the
    # schedule first (and letting the foreign key clear its tasks) took the rows the other way
    # round and could deadlock with it.
    session.execute(update(AgentTask).where(AgentTask.schedule_id == row.id).values(schedule_id=None))
    session.delete(row)
    session.flush()


def _start_from(session: Session, row: AgentSchedule, box: SecretBox, now: datetime) -> AgentTask | None:
    try:
        owner = _actor(session, row.workspace_id, row.created_by)
    except AppError:
        row.enabled = False
        row.next_run_at = None
        return None
    if ROLE_RANK[owner.role] < ROLE_RANK[Role.EDITOR]:
        row.enabled = False
        row.next_run_at = None
        return None
    title = _title(f"{row.name} · {now.astimezone(_zone(row.timezone)):%m-%d %H:%M}")
    mentions = [Mention.model_validate(m) for m in row.mentions or []]
    try:
        with session.begin_nested():
            task = _new_task(
                session,
                owner,
                box,
                goal=row.goal,
                title=title,
                template=row.template,
                mentions=mentions,
                approval=Approval(row.approval),
                timezone=row.timezone,
                provider_id=row.provider_id,
                model=row.model,
                schedule_id=row.id,
            )
    except AppError as exc:
        # No usable model right now: keep a failed task so the owner sees why nothing ran.
        task = AgentTask(
            workspace_id=row.workspace_id,
            created_by=row.created_by,
            source=TaskSource.SCHEDULE.value,
            schedule_id=row.id,
            title=title,
            goal=row.goal,
            template=row.template,
            mentions=row.mentions,
            approval=row.approval,
            timezone=row.timezone,
            status=TaskStatus.FAILED.value,
            error_code=exc.code,
            error_message=exc.message,
            finished_at=now,
            transcript=[],
        )
        session.add(task)
        session.flush()
        _notify_end(session, task)
    row.last_run_at = now
    row.last_task_id = task.id
    return task


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def start_due_schedules(session: Session, now: datetime, box: SecretBox) -> int:
    """Start the tasks of schedules whose time has come. A schedule whose previous task is still
    going skips this run rather than piling up."""
    rows = session.scalars(
        select(AgentSchedule)
        .where(AgentSchedule.enabled.is_(True), AgentSchedule.next_run_at <= now)
        .with_for_update(skip_locked=True)
    ).all()
    started = 0
    for row in rows:
        busy = row.last_task_id is not None and session.scalar(
            select(AgentTask.status).where(AgentTask.id == row.last_task_id)
        ) in {s.value for s in ACTIVE}
        # A workspace whose AI feature was switched off keeps its schedules but runs none of them.
        off = not workspace.has_feature(session, row.workspace_id, Feature.AI)
        if not busy and not off and _start_from(session, row, box, now) is not None:
            started += 1
        if row.enabled:
            row.next_run_at = next_run(Repeat(row.repeat), row.weekday, row.time, row.timezone, now)
    session.flush()
    return started


def run_schedule_now(
    session: Session, ctx: WorkspaceContext, schedule_id: uuid.UUID, box: SecretBox
) -> TaskDetail:
    row = _schedule(session, ctx, schedule_id)
    task = _start_from(session, row, box, utcnow())
    if task is None:
        raise Conflict("这个定时任务的设置人已经不能使用 AI 任务", code="agent_schedule_owner_gone")
    session.flush()
    return get_task(session, ctx, task.id)
