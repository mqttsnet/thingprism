"""Statistics for the 复盘 page, computed from publishing facts and the posts' platform metrics
(each with its source). Nothing here writes, estimates or fills in missing metrics."""

import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime, time, timedelta

from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.modules.accounts import service as accounts
from thingprism.modules.metrics import service as metrics
from thingprism.modules.metrics.schemas import Metric, MetricPoint
from thingprism.modules.publishing import service as publishing
from thingprism.modules.publishing.schemas import AttemptFact, JobFact, JobStatus
from thingprism.modules.workspace.service import WorkspaceContext

from .schemas import (
    AccountInsight,
    DayCount,
    InsightsOut,
    InsightTotals,
    PostMetrics,
    ProblemCount,
    VariantMetrics,
    WorkInsight,
)

Points = dict[uuid.UUID, dict[Metric, MetricPoint]]

PROBLEMS: dict[str, tuple[str, str]] = {
    "failed": ("发布失败", "提交之前出错，没有发出去，可以直接重试。"),
    "needs_attention": ("需要人工", "停在需要人处理的地方：在浏览器里手动完成，或核对是否已经发出。"),
    "challenge": ("平台验证", "平台要求验证身份（验证码、短信等），需要接管浏览器处理。"),
    "logged_out": ("登录失效", "账号需要重新登录，登录后任务会继续。"),
    "interrupted": ("执行中断", "执行节点停止或失联；不确定有没有发出的任务交给人核对。"),
    "blocked": ("代理出口变化", "代理的出口地址和上次不同，按设置停止了发布。"),
    "page_changed": (
        "平台页面变了",
        "平台改了发布页，执行节点找不到要填的地方，没有发出。多个账号遇到时会暂停这个平台的队列，适配更新后重试。",
    ),
}
PENDING = {JobStatus.SCHEDULED, JobStatus.QUEUED, JobStatus.RUNNING}
WORKS_SHOWN = 100


def outcome_of(job: JobFact) -> str | None:
    """How a succeeded job is known to be out: ``published``, ``in_review`` or ``confirmed``."""
    if job.status != JobStatus.SUCCEEDED:
        return None
    if job.completed_by == "user":
        return "confirmed"
    return "in_review" if "审核" in job.message else "published"


def overview(
    session: Session,
    ctx: WorkspaceContext,
    *,
    days: int,
    platform: str | None = None,
    account_id: uuid.UUID | None = None,
    tz_offset: int = 0,
) -> InsightsOut:
    """The last ``days`` days including today, in the caller's time zone (minutes east of UTC)."""
    offset = timedelta(minutes=tz_offset)
    until = utcnow()
    first_day = (until + offset).date() - timedelta(days=days - 1)
    since = datetime.combine(first_day, time.min, tzinfo=UTC) - offset
    jobs, attempts = publishing.facts(
        session, ctx, since=since, until=until, platform=platform, account_id=account_id
    )
    published = [j for j in jobs if j.status == JobStatus.SUCCEEDED]
    points = metrics.latest(session, ctx.workspace_id, [j.id for j in published])
    return InsightsOut(
        since=since,
        until=until,
        totals=_totals(jobs),
        daily=_daily(jobs, offset),
        works=_works(jobs, points),
        accounts=_accounts(session, ctx, jobs, attempts, points, platform=platform, account_id=account_id),
        problems=_problems(attempts),
        metrics=metrics.sums(points.get(j.id, {}) for j in published),
        metric_posts=len(published),
        truncated=max(len(jobs), len(attempts)) >= publishing.FACTS_LIMIT,
    )


def _totals(jobs: list[JobFact]) -> InsightTotals:
    outcomes = Counter(outcome_of(j) for j in jobs)
    statuses = Counter(j.status for j in jobs)
    return InsightTotals(
        works=len({j.work_id or j.work_title for j in jobs}),
        jobs=len(jobs),
        published=outcomes["published"],
        in_review=outcomes["in_review"],
        confirmed=outcomes["confirmed"],
        failed=statuses[JobStatus.FAILED],
        attention=statuses[JobStatus.AWAITING_CONFIRMATION],
        pending=sum(statuses[s] for s in PENDING),
        cancelled=statuses[JobStatus.CANCELLED],
    )


def _daily(jobs: list[JobFact], offset: timedelta) -> list[DayCount]:
    counts: Counter[tuple[str, str]] = Counter()
    days = {}
    for job in jobs:
        if job.status == JobStatus.SUCCEEDED and job.finished_at is not None:
            day = (job.finished_at + offset).date()
            days[day.isoformat()] = day
            counts[(day.isoformat(), job.platform)] += 1
    return [
        DayCount(day=days[day], platform=platform, published=count)
        for (day, platform), count in sorted(counts.items())
    ]


def _variants(published: list[JobFact], points: Points) -> list[VariantMetrics]:
    by_variant: dict[tuple[uuid.UUID | None, str], list[JobFact]] = defaultdict(list)
    for job in published:  # newest first
        by_variant[(job.document_id, job.platform)].append(job)
    return [
        VariantMetrics(
            document_id=document_id,
            platform=platform,
            metrics=metrics.sums(points.get(j.id, {}) for j in group),
            posts=[
                PostMetrics(
                    job_id=j.id,
                    account_id=j.account_id,
                    account_name=j.account_name,
                    finished_at=j.finished_at,
                    metrics=metrics.sums([points.get(j.id, {})]),
                )
                for j in group
            ],
        )
        for (document_id, platform), group in by_variant.items()
    ]


def _works(jobs: list[JobFact], points: Points) -> list[WorkInsight]:
    groups: dict[uuid.UUID | str, list[JobFact]] = defaultdict(list)
    for job in jobs:
        groups[job.work_id or f"deleted:{job.work_title}"].append(job)
    rows = []
    for group in groups.values():
        statuses = Counter(j.status for j in group)
        latest = max(group, key=lambda j: j.finished_at or j.created_at)
        published = [j for j in group if j.status == JobStatus.SUCCEEDED]
        rows.append(
            WorkInsight(
                work_id=latest.work_id,
                title=latest.work_title,
                platforms=sorted({j.platform for j in group}),
                accounts=len({j.account_id or j.account_name for j in group}),
                jobs=len(group),
                succeeded=statuses[JobStatus.SUCCEEDED],
                failed=statuses[JobStatus.FAILED],
                attention=statuses[JobStatus.AWAITING_CONFIRMATION],
                pending=sum(statuses[s] for s in PENDING),
                last_at=latest.finished_at or latest.created_at,
                published=len(published),
                metrics=metrics.sums(points.get(j.id, {}) for j in published),
                variants=_variants(published, points),
            )
        )
    rows.sort(key=lambda r: r.last_at, reverse=True)
    return rows[:WORKS_SHOWN]


def _accounts(
    session: Session,
    ctx: WorkspaceContext,
    jobs: list[JobFact],
    attempts: list[AttemptFact],
    points: Points,
    *,
    platform: str | None,
    account_id: uuid.UUID | None,
) -> list[AccountInsight]:
    by_account: dict[uuid.UUID, list[JobFact]] = defaultdict(list)
    for job in jobs:
        if job.account_id is not None:
            by_account[job.account_id].append(job)
    last_problem: dict[uuid.UUID, AttemptFact] = {}
    for attempt in attempts:  # newest first
        if attempt.account_id is not None and attempt.outcome != "succeeded":
            last_problem.setdefault(attempt.account_id, attempt)

    rows = []
    for account in accounts.list_accounts(session, ctx, platform=platform):
        if account_id is not None and account.id != account_id:
            continue
        group = by_account.get(account.id, [])
        statuses = Counter(j.status for j in group)
        published = [j.finished_at for j in group if j.status == JobStatus.SUCCEEDED and j.finished_at]
        problem = last_problem.get(account.id)
        rows.append(
            AccountInsight(
                account_id=account.id,
                name=account.name,
                platform=account.platform,
                status_label=account.status_label,
                paused=account.paused,
                jobs=len(group),
                succeeded=statuses[JobStatus.SUCCEEDED],
                failed=statuses[JobStatus.FAILED],
                attention=statuses[JobStatus.AWAITING_CONFIRMATION],
                last_published_at=max(published, default=None),
                last_problem=_problem_text(problem) if problem else None,
                last_problem_at=problem.ended_at if problem else None,
                metrics=metrics.sums(points.get(j.id, {}) for j in group if j.status == JobStatus.SUCCEEDED),
            )
        )
    rows.sort(key=lambda r: (-r.jobs, r.platform, r.name))
    return rows


def _problem_text(attempt: AttemptFact) -> str:
    label = PROBLEMS.get(attempt.outcome, (attempt.outcome, ""))[0]
    return f"{label}：{attempt.message}" if attempt.message else label


def _problems(attempts: list[AttemptFact]) -> list[ProblemCount]:
    counts: Counter[str] = Counter()
    accounts_hit: dict[str, set[uuid.UUID | str]] = defaultdict(set)
    for attempt in attempts:
        if attempt.outcome == "succeeded":
            continue
        counts[attempt.outcome] += 1
        accounts_hit[attempt.outcome].add(attempt.account_id or attempt.platform)
    return [
        ProblemCount(
            outcome=outcome,
            label=PROBLEMS.get(outcome, (outcome, ""))[0],
            hint=PROBLEMS.get(outcome, ("", ""))[1],
            count=count,
            accounts=len(accounts_hit[outcome]),
        )
        for outcome, count in sorted(counts.items(), key=lambda item: (-item[1], _rank(item[0])))
    ]


def _rank(outcome: str) -> int:
    order = list(PROBLEMS)
    return order.index(outcome) if outcome in order else len(order)
