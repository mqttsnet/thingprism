"""``publishing.*``: the publishing queue, read and acted on.

Publishing acts on a platform; in an AI task and over MCP it always waits for a member. Nothing here
reaches a platform any other way than the publishing queue the pages use.
"""

import uuid
from typing import Any

from pydantic import Field

from thingprism.core.errors import Conflict
from thingprism.modules.accounts import service as accounts
from thingprism.modules.content import service as content
from thingprism.modules.platforms import service as platforms
from thingprism.modules.platforms.schemas import Issue
from thingprism.modules.publishing import service as publishing
from thingprism.modules.publishing.schemas import (
    JobRetryIn,
    JobStatus,
    PublishIn,
    PublishItem,
    PublishMode,
    RescheduleIn,
)

from .base import MAX_PUBLISH_TARGETS, Args, Tool, ToolContext, parse_time, when, zone


class ListJobs(Args):
    status: list[JobStatus] = Field(
        default_factory=list,
        description="scheduled、queued、running、awaiting_confirmation、succeeded、failed、cancelled；留空表示全部",
    )
    needs_attention: bool = Field(default=False, description="只看失败、结果待确认等需要人处理的")
    work_id: uuid.UUID | None = None
    account_id: uuid.UUID | None = None
    limit: int = Field(default=20, ge=1, le=50)


def _job_row(t: ToolContext, j: Any) -> dict[str, Any]:
    return {
        "id": j.id,
        "status": j.status,
        "status_label": j.status_label,
        "platform": j.platform,
        "account": j.account_name,
        "account_id": j.account_id,
        "work_title": j.work_title,
        "title": j.title,
        "scheduled_at": when(j.scheduled_at),
        "finished_at": when(j.finished_at),
        "message": j.message,
        "waiting_because": j.waiting,
        "receipt_url": j.receipt_url,
        "needs_review": j.needs_review,
        "link": t.link(f"publish?job={j.id}"),
    }


def _list_jobs(t: ToolContext, a: ListJobs) -> dict[str, Any]:
    page = publishing.list_jobs(
        t.session,
        t.ctx,
        status=list(a.status) or None,
        attention=a.needs_attention,
        work_id=a.work_id,
        account_id=a.account_id,
        limit=a.limit,
    )
    return {"total": page.total, "jobs": [_job_row(t, j) for j in page.items]}


class JobRef(Args):
    job_id: uuid.UUID


def _get_job(t: ToolContext, a: JobRef) -> dict[str, Any]:
    job = publishing.get_job(t.session, t.ctx, a.job_id)
    return {
        **_job_row(t, job),
        "attempts": [
            {
                "no": at.attempt_no,
                "phase": at.phase,
                "outcome": at.outcome,
                "message": at.message,
                "runner": at.runner_name,
                "started_at": when(at.started_at),
                "ended_at": when(at.ended_at),
            }
            for at in job.attempts_detail
        ],
    }


class Publish(Args):
    variant_id: uuid.UUID
    account_ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_PUBLISH_TARGETS)
    start_at: str = Field(
        default="", description="开始时间，ISO 8601 带时区，例如 2026-12-10T10:00:00+08:00；留空表示立即发布"
    )
    interval_minutes: int = Field(default=0, ge=0, le=1440, description="多个账号时，每个之间间隔几分钟")
    mode: PublishMode = Field(
        default=PublishMode.SEMI,
        description=(
            "semi（默认，半自动）：执行节点把内容填进平台的发布页，停在发布前，由成员核对后自己点发布；"
            "auto：执行节点直接发布。海外平台通过官方接口发布，只能用 auto"
        ),
    )


def _confirmations(t: ToolContext, a: Publish) -> list[Issue]:
    """The compliance warnings the approval card shows; approving it confirms them."""
    v = content.variant_review(t.session, t.ctx, a.variant_id)
    return publishing.confirmations(v.platform, v.issues, len(dict.fromkeys(a.account_ids)))


def _publish(t: ToolContext, a: Publish) -> dict[str, Any]:
    targets = len(dict.fromkeys(a.account_ids))
    if t.budget is not None and t.budget.published + targets > MAX_PUBLISH_TARGETS:
        raise Conflict(
            f"一个 AI 任务最多发布到 {MAX_PUBLISH_TARGETS} 个账号，已用 {t.budget.published} 个",
            code="agent_publish_limit",
        )
    result = publishing.enqueue(
        t.session,
        t.ctx,
        PublishIn(
            request_key=f"agent:{t.key}"[:128],
            items=[PublishItem(variant_id=a.variant_id, account_ids=list(dict.fromkeys(a.account_ids)))],
            start_at=parse_time(t, a.start_at),
            interval_minutes=a.interval_minutes,
            mode=a.mode,
            confirmed=[i.code for i in _confirmations(t, a)],
        ),
    )
    if t.budget is not None and not result.replayed:
        t.budget.published += len(result.jobs)
    return {"jobs": [_job_row(t, j) for j in result.jobs], "link": t.link("publish")}


def _publish_summary(t: ToolContext, a: Publish) -> str:
    v = content.variant_review(t.session, t.ctx, a.variant_id)
    names = accounts.account_names(t.session, a.account_ids)
    who = "、".join(names[i][1] for i in dict.fromkeys(a.account_ids) if i in names) or "（账号不存在）"
    at = parse_time(t, a.start_at) if a.start_at.strip() else None
    start = f"{at.astimezone(zone(t.timezone)):%m-%d %H:%M} 开始" if at else "立即"
    gap = f"，每个间隔 {a.interval_minutes} 分钟" if a.interval_minutes and len(a.account_ids) > 1 else ""
    warnings = "".join(f"\n注意：{i.message}" for i in _confirmations(t, a))
    if a.mode == PublishMode.SEMI:
        return (
            f"把「{v.title or v.work_title}」（{platforms.platform_name(v.platform)}）填进 {who} 的发布页，"
            f"{start}{gap}，停在发布前等你点发布{warnings}"
        )
    name = platforms.platform_name(v.platform)
    return f"发布「{v.title or v.work_title}」（{name}）到 {who}，{start}{gap}{warnings}"


def _job_label(t: ToolContext, job_id: uuid.UUID) -> str:
    job = publishing.get_job(t.session, t.ctx, job_id)
    return f"「{job.title or job.work_title}」→ {job.account_name}（{job.status_label}）"


def _retry(t: ToolContext, a: JobRef) -> dict[str, Any]:
    job = publishing.get_job(t.session, t.ctx, a.job_id)
    if job.needs_review:
        raise Conflict(
            "这条发布可能已经到达平台，需要成员先在平台上核对，再在发布页重试", code="job_needs_review"
        )
    return {"job": _job_row(t, publishing.retry(t.session, t.ctx, a.job_id, JobRetryIn()))}


def _cancel(t: ToolContext, a: JobRef) -> dict[str, Any]:
    return {"job": _job_row(t, publishing.cancel(t.session, t.ctx, a.job_id))}


class Reschedule(Args):
    job_id: uuid.UUID
    start_at: str = Field(description="新的时间，ISO 8601 带时区；空字符串表示立即发布")


def _reschedule(t: ToolContext, a: Reschedule) -> dict[str, Any]:
    at = parse_time(t, a.start_at)
    return {
        "job": _job_row(t, publishing.reschedule(t.session, t.ctx, a.job_id, RescheduleIn(scheduled_at=at)))
    }


CAPABILITIES = [
    Tool(
        "list_publish_jobs",
        "列出发布任务",
        "列出发布任务，可按状态、作品、账号筛选，或只看需要处理的。",
        "publishing.read",
        ListJobs,
        _list_jobs,
    ),
    Tool(
        "get_publish_job",
        "查看发布任务",
        "查看一条发布任务的详情和每次尝试的结果、失败原因。",
        "publishing.read",
        JobRef,
        _get_job,
    ),
    Tool(
        "publish",
        "发布",
        "把一份平台稿发布到一个或多个账号，立即或定时。默认半自动：填好发布页后由成员自己点发布。"
        "发布前确认平台稿没有错误、账号登录正常。"
        f"一个任务最多 {MAX_PUBLISH_TARGETS} 个账号。",
        "publishing.publish",
        Publish,
        _publish,
        _publish_summary,
    ),
    Tool(
        "retry_publish",
        "重试发布",
        "重试失败的发布。结果待核对的发布不能由 AI 重试。",
        "publishing.manage",
        JobRef,
        _retry,
        lambda t, a: "重试 " + _job_label(t, a.job_id),
    ),
    Tool(
        "cancel_publish",
        "取消发布",
        "取消还没开始的发布。",
        "publishing.manage",
        JobRef,
        _cancel,
        lambda t, a: "取消 " + _job_label(t, a.job_id),
    ),
    Tool(
        "reschedule_publish",
        "改发布时间",
        "修改还没开始的发布的时间。",
        "publishing.manage",
        Reschedule,
        _reschedule,
        lambda t, a: f"把 {_job_label(t, a.job_id)} 改到 {a.start_at or '立即'}",
    ),
]
