"""Publishing: snapshots, jobs and attempts.

Rules:

- R1 a job runs only while it holds its account's lease, taken when a runner claims it.
- R2 a submission carries a request key; the same key with the same content returns the jobs it
  created, the same key with different content is refused.
- R3 every runner report carries ``attempt_no``; a report for another attempt is dropped.
- R4 once an attempt may have reached the platform (``submitting``), it is never retried by
  itself: an interruption or an unclear end becomes ``awaiting_confirmation`` and a member decides.
  A restart turns every running job into ``awaiting_confirmation``.
- R5 a job sends its snapshot, never the live document.

A semi-automatic job (``mode=semi``) never reaches ``submitting``: the runner fills the post in and
hands the page to a member, who publishes it on the platform and confirms it here.

A platform's queue can be paused per workspace (``PlatformQueue``): its due jobs wait until an admin
resumes it. It pauses by itself when the platform's page changed (``page_changed``) for several
accounts in a short while, so one change does not fail account after account.
"""

import hashlib
import json
import uuid
from collections.abc import Collection
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict, Forbidden, NotFound
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import AccountStatus, LeaseHolder
from thingprism.modules.audit import service as audit
from thingprism.modules.content import service as content
from thingprism.modules.content.schemas import Publication
from thingprism.modules.identity import service as identity
from thingprism.modules.media import service as media
from thingprism.modules.media.schemas import AssetRef, HolderType
from thingprism.modules.platforms import service as platforms
from thingprism.modules.platforms.schemas import Issue, IssueLevel
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import (
    Ack,
    EnvironmentSpec,
    MediaFile,
    PostSpec,
    ProxySettings,
    PublishTask,
    Report,
    ReportState,
)

from .models import PlatformQueue, PublicationSnapshot, PublishAttempt, PublishJob, PublishRequest
from .schemas import (
    ACTIVE,
    JOB_STATUS_LABELS,
    REVIEW_PHASES,
    SEMI_READY_LABEL,
    AttemptFact,
    AttemptOut,
    Confirmation,
    ConfirmIn,
    HistoryIn,
    JobCounts,
    JobDetail,
    JobFact,
    JobOut,
    JobPage,
    JobReason,
    JobRetryIn,
    JobStatus,
    OfficialTask,
    PauseReason,
    Phase,
    PlatformPauseIn,
    PlatformPauseOut,
    PostRef,
    PublishCheck,
    PublishCheckIn,
    PublishIn,
    PublishMode,
    PublishResult,
    PublishSummary,
    RescheduleIn,
    SnapshotMedia,
    SnapshotOut,
)

MAX_JOBS = 500
MAX_AHEAD = timedelta(days=366)
LOST_RUNNER = timedelta(seconds=accounts.ONLINE_SECONDS * 2)
"""A running job whose runner has been silent this long is treated as interrupted."""
STUCK = timedelta(minutes=30)
"""A running job without any report for this long is treated as interrupted."""
OPTION_KEYS = ("visibility", "allow_download", "declaration")
PAGE_CHANGES_BEFORE_PAUSE = 3
PAGE_CHANGE_ACCOUNTS = 2
PAGE_CHANGE_WINDOW = timedelta(hours=1)
"""A platform's queue pauses by itself after this many page changes on at least this many accounts
within this window, with no successful post on the platform since (and none before a resume
counts). One account alone may see a page the platform is still trying out; that account's own
breaker (``accounts.FAILURES_BEFORE_PAUSE``) covers it."""
SEMI_READY = "内容已经填好，停在了发布前。打开页面核对后在平台上点发布，发完回来点「已在平台发布」"


class RequestConflict(Conflict):
    def __init__(self) -> None:
        super().__init__(
            "这个发布请求已经提交过，但内容不同。请重新打开发布窗口再提交。", code="publish_request_conflict"
        )


SAME_CONTENT = "same_content_accounts"


class NeedsConfirmation(Conflict):
    def __init__(self, pending: list[Confirmation]) -> None:
        super().__init__(
            f"发布前有 {len(pending)} 项提醒需要你确认",
            code="needs_confirmation",
            details={"confirmations": [c.model_dump(mode="json") for c in pending]},
        )


def confirmations(platform: str, issues: list[Issue], accounts_count: int) -> list[Issue]:
    """The compliance warnings a member confirms before a version with these issues goes to this
    many accounts of its platform."""
    found = [issue for issue in issues if issue.confirm and issue.level == IssueLevel.WARNING]
    if accounts_count > 1:
        name = platforms.platform_name(platform)
        found.append(
            Issue(
                code=SAME_CONTENT,
                level=IssueLevel.WARNING,
                field="accounts",
                message=(
                    f"同一篇内容发到{name}的 {accounts_count} 个账号。平台会把多个账号发相同内容当作搬运"
                    "或营销号，可能限流或处罚；建议每个账号单独改写，或只发一个账号"
                ),
                confirm=True,
            )
        )
    return found


class NeedsReview(Conflict):
    def __init__(self, attempts: int) -> None:
        super().__init__(
            "这条任务可能已经发到平台上了。请先到平台核对，确认没有发出后再重试。",
            code="publish_needs_review",
            details={"attempts": attempts},
        )


# ---------------------------------------------------------------- helpers


def _job(session: Session, ctx: WorkspaceContext, job_id: uuid.UUID) -> PublishJob:
    job = session.get(PublishJob, job_id)
    if job is None or job.workspace_id != ctx.workspace_id:
        raise NotFound("发布任务不存在")
    return job


def _acting(session: Session, ctx: WorkspaceContext, job: PublishJob) -> None:
    if job.account_id is None:
        if accounts.granted_ids(session, ctx) is not None:
            raise Forbidden("账号已删除，只有管理员可以处理这条任务", code="account_not_granted")
        return
    if not accounts.can_use(session, ctx, job.account_id):
        raise Forbidden("你没有使用这个账号的权限，请联系管理员授权", code="account_not_granted")


def _media(ref: AssetRef) -> dict[str, Any]:
    return {"asset_id": str(ref.id), "sha256": ref.sha256, "name": ref.name, "media_type": ref.media_type}


def _post_text(snapshot: PublicationSnapshot) -> str:
    parts = [snapshot.title.strip()] if snapshot.title.strip() else []
    if snapshot.text.strip():
        parts.append(snapshot.text.strip())
    if snapshot.tags:
        parts.append(" ".join(f"#{tag}" for tag in snapshot.tags))
    if snapshot.price:
        parts.append(f"售价：¥{snapshot.price}")
    return "\n\n".join(parts) + "\n"


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise AppError("时间需要带时区", code="naive_datetime")
    return value


# ---------------------------------------------------------------- queueing


def _signature(data: PublishIn, hashes: dict[uuid.UUID, str]) -> str:
    canonical = {
        "items": [
            {
                "variant": str(item.variant_id),
                "content": hashes[item.variant_id],
                "accounts": [str(a) for a in item.account_ids],
            }
            for item in data.items
        ],
        "start_at": _aware(data.start_at).timestamp() if data.start_at else None,
        "interval": data.interval_minutes,
    }
    if data.mode != PublishMode.AUTO:
        # Only when set, so requests stored before modes existed keep their signature.
        canonical["mode"] = data.mode.value
    if data.confirmed:
        canonical["confirmed"] = sorted(set(data.confirmed))
    return hashlib.sha256(json.dumps(canonical, sort_keys=True).encode()).hexdigest()


def check(session: Session, ctx: WorkspaceContext, data: PublishCheckIn) -> PublishCheck:
    """The compliance warnings of these platform versions as they are now. Records nothing."""
    found: list[Confirmation] = []
    for item in data.items:
        v = content.variant_review(session, ctx, item.variant_id)
        found += [
            Confirmation(
                variant_id=v.document_id,
                platform=v.platform,
                title=v.title or v.work_title,
                code=issue.code,
                message=issue.message,
            )
            for issue in confirmations(v.platform, v.issues, len(dict.fromkeys(item.account_ids)))
        ]
    return PublishCheck(confirmations=found)


def _replay(session: Session, ctx: WorkspaceContext, request: PublishRequest) -> PublishResult:
    ids = [uuid.UUID(i) for i in request.job_ids]
    jobs = {j.id: j for j in session.scalars(select(PublishJob).where(PublishJob.id.in_(ids)))}
    ordered = [jobs[i] for i in ids if i in jobs]
    return PublishResult(
        batch_id=ordered[0].batch_id if ordered else uuid.UUID(int=0),
        jobs=_jobs_out(session, ctx, ordered),
        replayed=True,
    )


def enqueue(session: Session, ctx: WorkspaceContext, data: PublishIn) -> PublishResult:
    """Queue platform versions on accounts. The whole submission is one transaction."""
    variant_ids = list(dict.fromkeys(item.variant_id for item in data.items))
    if len(variant_ids) != len(data.items):
        raise AppError("同一份平台稿只能出现一次", code="duplicate_variant")
    hashes = content.draft_hashes(session, ctx, variant_ids)
    signature = _signature(data, hashes)

    existing = session.get(PublishRequest, (ctx.workspace_id, data.request_key))
    if existing is not None:
        if existing.signature != signature:
            raise RequestConflict()
        return _replay(session, ctx, existing)
    request = PublishRequest(workspace_id=ctx.workspace_id, key=data.request_key, signature=signature)
    try:
        with session.begin_nested():
            session.add(request)
    except IntegrityError:
        # The same request is being handled concurrently: answer like a replay once it is stored.
        session.expire_all()
        existing = session.get(PublishRequest, (ctx.workspace_id, data.request_key))
        if existing is None or existing.signature != signature:
            raise RequestConflict() from None
        return _replay(session, ctx, existing)

    now = utcnow()
    start = _aware(data.start_at) if data.start_at else None
    if start is not None:
        if start < now - timedelta(minutes=1):
            raise AppError("发布时间已经过去了，请选择以后的时间", code="start_in_past")
        if start > now + MAX_AHEAD:
            raise AppError("发布时间最多安排在一年以内", code="start_too_far")

    total = sum(len(item.account_ids) for item in data.items)
    if total > MAX_JOBS:
        raise AppError(f"一次最多发布 {MAX_JOBS} 条", code="too_many_jobs")

    plans: list[tuple[Publication, list[uuid.UUID]]] = []
    pending: list[Confirmation] = []
    for item in data.items:
        pub = content.publication(session, ctx, item.variant_id)
        errors = [issue for issue in pub.issues if issue.level == IssueLevel.ERROR]
        if errors:
            raise AppError(
                f"{platforms.platform_name(pub.platform)}平台稿还有 {len(errors)} 个问题，处理后再发布",
                code="variant_has_errors",
                details={"variant_id": str(pub.document_id), "issues": [e.message for e in errors]},
            )
        account_ids = list(dict.fromkeys(item.account_ids))
        for account_id in account_ids:
            account = accounts.require_use(session, ctx, account_id)
            if account.platform != pub.platform:
                raise AppError(
                    f"账号「{account.name}」不是{platforms.platform_name(pub.platform)}账号",
                    code="account_platform_mismatch",
                )
            if account.status == AccountStatus.DISABLED.value:
                raise AppError(f"账号「{account.name}」已停用", code="account_disabled")
        if data.mode == PublishMode.SEMI and platforms.is_official(pub.platform):
            raise AppError(
                f"{platforms.platform_name(pub.platform)}通过官方接口发布，没有半自动模式，请选择自动发布",
                code="semi_auto_unsupported",
            )
        pending += [
            Confirmation(
                variant_id=pub.document_id,
                platform=pub.platform,
                title=pub.title or pub.work_title,
                code=issue.code,
                message=issue.message,
            )
            for issue in confirmations(pub.platform, pub.issues, len(account_ids))
            if issue.code not in data.confirmed
        ]
        plans.append((pub, account_ids))
    if pending:
        raise NeedsConfirmation(pending)

    batch_id = uuid.uuid4()
    jobs: list[PublishJob] = []
    position = 0
    for pub, account_ids in plans:
        snapshot = PublicationSnapshot(
            workspace_id=ctx.workspace_id,
            work_id=pub.work_id,
            document_id=pub.document_id,
            revision_id=pub.revision_id,
            revision_number=pub.revision_number,
            work_title=pub.work_title[:200],
            platform=pub.platform,
            format=pub.format,
            title=pub.title,
            text=pub.text,
            tags=pub.tags,
            cover=_media(pub.cover) if pub.cover else None,
            images=[_media(ref) for ref in pub.images],
            video=_media(pub.video) if pub.video else None,
            options={k: str(v) for k, v in pub.fields.items() if k in OPTION_KEYS and v and v != "default"},
            price=str(pub.fields.get("price") or "") or None,
            created_by=ctx.user.id,
        )
        session.add(snapshot)
        session.flush()
        refs = [*pub.images, *([pub.cover] if pub.cover else []), *([pub.video] if pub.video else [])]
        media.set_references(session, ctx.workspace_id, HolderType.SNAPSHOT, snapshot.id, refs)
        names = accounts.account_names(session, account_ids)
        for account_id in account_ids:
            at: datetime | None = None
            if start is not None:
                at = start + timedelta(minutes=data.interval_minutes * position)
            elif data.interval_minutes and position:
                at = now + timedelta(minutes=data.interval_minutes * position)
            job = PublishJob(
                workspace_id=ctx.workspace_id,
                batch_id=batch_id,
                position=position,
                snapshot_id=snapshot.id,
                work_id=pub.work_id,
                account_id=account_id,
                account_name=names[account_id][1],
                platform=pub.platform,
                status=(JobStatus.SCHEDULED if at else JobStatus.QUEUED).value,
                phase=Phase.READY.value,
                mode=data.mode.value,
                scheduled_at=at,
                message="",
                created_by=ctx.user.id,
                created_at=now,
                updated_at=now,
            )
            session.add(job)
            jobs.append(job)
            position += 1
        session.flush()
        for job in jobs[-len(account_ids) :]:
            audit.record(
                session,
                ctx,
                "publish.enqueued",
                target_type="job",
                target_id=job.id,
                target_label=pub.title or pub.work_title,
                account_id=job.account_id,
                details={
                    "platform": pub.platform,
                    "scheduled_at": job.scheduled_at.isoformat() if job.scheduled_at else None,
                    "mode": job.mode,
                    "confirmed": [i.code for i in confirmations(pub.platform, pub.issues, len(account_ids))],
                    "ai_generated": pub.ai_generated,
                },
            )
    request.job_ids = [str(job.id) for job in jobs]
    session.flush()
    return PublishResult(batch_id=batch_id, jobs=_jobs_out(session, ctx, jobs), replayed=False)


# ---------------------------------------------------------------- reading


def _waiting(
    job: PublishJob,
    states: dict[uuid.UUID, accounts.AccountState],
    paused: dict[str, PlatformQueue],
    now: datetime,
) -> str | None:
    if job.status not in (JobStatus.QUEUED.value, JobStatus.SCHEDULED.value):
        return None
    if job.status == JobStatus.SCHEDULED.value and job.scheduled_at and job.scheduled_at > now:
        return None
    queue = paused.get(job.platform)
    if queue is not None:
        name = platforms.platform_name(job.platform)
        if queue.reason == PauseReason.PAGE_CHANGED.value:
            return f"{name}的发布页变了，发布队列已暂停，管理员恢复后自动开始"
        return f"{name}的发布队列已被管理员暂停，恢复后自动开始"
    state = states.get(job.account_id) if job.account_id else None
    if state is None:
        return "账号已删除"
    if state.status == AccountStatus.DISABLED.value:
        return "账号已停用"
    official = platforms.is_official(job.platform)
    if state.status == AccountStatus.LOGGED_OUT.value:
        return "账号还没有授权，授权后自动开始" if official else "账号未登录，登录后自动开始"
    if state.status == AccountStatus.NEEDS_VERIFICATION.value:
        return "平台要求验证，处理后自动继续"
    if state.paused_reason is not None:
        return f"账号队列已暂停：{state.paused_reason}"
    if official:
        if state.lease_holder is not None and state.lease_holder != job.id:
            return "等待这个账号的上一项操作结束"
        return "即将通过官方接口发布"
    if state.runner_name is None:
        return "账号没有指定执行节点"
    if not state.runner_online:
        return f"执行节点「{state.runner_name}」不在线"
    if state.lease_holder is not None and state.lease_holder != job.id:
        return "等待这个账号的上一项操作结束"
    return "即将开始"


def _jobs_out(session: Session, ctx: WorkspaceContext, jobs: list[PublishJob]) -> list[JobOut]:
    if not jobs:
        return []
    snapshots = {
        s.id: s
        for s in session.scalars(
            select(PublicationSnapshot).where(PublicationSnapshot.id.in_({j.snapshot_id for j in jobs}))
        )
    }
    states = accounts.account_states(session, {j.account_id for j in jobs if j.account_id})
    paused = _paused(session, ctx.workspace_id)
    allowed = accounts.granted_ids(session, ctx)
    names = identity.display_names(session, [j.created_by for j in jobs])
    now = utcnow()
    out: list[JobOut] = []
    for job in jobs:
        snap = snapshots[job.snapshot_id]
        first = snap.cover or (snap.images[0] if snap.images else None)
        out.append(
            JobOut(
                id=job.id,
                batch_id=job.batch_id,
                status=JobStatus(job.status),
                status_label=_status_label(job),
                phase=Phase(job.phase),
                mode=PublishMode(job.mode),
                platform=job.platform,
                account_id=job.account_id,
                account_name=job.account_name,
                work_id=job.work_id,
                work_title=snap.work_title,
                document_id=snap.document_id,
                title=snap.title or snap.work_title,
                thumbnail_asset_id=uuid.UUID(first["asset_id"]) if first else None,
                format=snap.format,
                scheduled_at=job.scheduled_at,
                created_at=job.created_at,
                updated_at=job.updated_at,
                finished_at=job.finished_at,
                attempts=job.attempts,
                message=job.message,
                reason=JobReason(job.reason) if job.reason in JobReason._value2member_map_ else None,
                reason_step=job.reason_step if job.reason else None,
                waiting=_waiting(job, states, paused, now),
                receipt_url=job.receipt_url,
                completed_by=job.completed_by,
                can_act=allowed is None or (job.account_id is not None and job.account_id in allowed),
                needs_review=_needs_review(job),
                created_by_name=names.get(job.created_by) if job.created_by else None,
            )
        )
    return out


def _status_label(job: PublishJob) -> str:
    if (
        job.mode == PublishMode.SEMI.value
        and job.status == JobStatus.AWAITING_CONFIRMATION.value
        and job.phase == Phase.MANUAL.value
    ):
        return SEMI_READY_LABEL
    return JOB_STATUS_LABELS[JobStatus(job.status)]


def _needs_review(job: PublishJob) -> bool:
    return job.phase in {p.value for p in REVIEW_PHASES}


def _filters(
    ctx: WorkspaceContext,
    *,
    platform: str | None,
    account_id: uuid.UUID | None,
    work_id: uuid.UUID | None,
    q: str | None,
    since: datetime | None,
    until: datetime | None,
) -> list[Any]:
    conditions: list[Any] = [PublishJob.workspace_id == ctx.workspace_id]
    if platform:
        conditions.append(PublishJob.platform == platform)
    if account_id:
        conditions.append(PublishJob.account_id == account_id)
    if work_id:
        conditions.append(PublishJob.work_id == work_id)
    when = func.coalesce(PublishJob.scheduled_at, PublishJob.created_at)
    if since:
        conditions.append(when >= since)
    if until:
        conditions.append(when < until)
    if q and q.strip():
        pattern = f"%{_escape_like(q.strip().lower())}%"
        titles = select(PublicationSnapshot.id).where(
            or_(
                func.lower(PublicationSnapshot.title).like(pattern, escape="\\"),
                func.lower(PublicationSnapshot.work_title).like(pattern, escape="\\"),
            )
        )
        conditions.append(
            or_(
                PublishJob.snapshot_id.in_(titles),
                func.lower(PublishJob.account_name).like(pattern, escape="\\"),
            )
        )
    return conditions


def _attention(now: datetime) -> Any:
    return or_(
        PublishJob.status == JobStatus.AWAITING_CONFIRMATION.value,
        and_(PublishJob.status == JobStatus.FAILED.value, PublishJob.updated_at >= now - timedelta(days=7)),
    )


def list_jobs(
    session: Session,
    ctx: WorkspaceContext,
    *,
    status: list[JobStatus] | None = None,
    attention: bool = False,
    platform: str | None = None,
    account_id: uuid.UUID | None = None,
    work_id: uuid.UUID | None = None,
    q: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    order: str = "recent",
    limit: int = 50,
    offset: int = 0,
) -> JobPage:
    conditions = _filters(
        ctx, platform=platform, account_id=account_id, work_id=work_id, q=q, since=since, until=until
    )
    counts = JobCounts(
        **{
            row[0]: row[1]
            for row in session.execute(
                select(PublishJob.status, func.count()).where(*conditions).group_by(PublishJob.status)
            )
        }
    )
    now = utcnow()
    if status:
        conditions.append(PublishJob.status.in_([s.value for s in status]))
    if attention:
        conditions.append(_attention(now))
    total = session.scalar(select(func.count()).select_from(PublishJob).where(*conditions)) or 0
    query = select(PublishJob).where(*conditions)
    if order == "upcoming":
        query = query.order_by(
            func.coalesce(PublishJob.scheduled_at, PublishJob.created_at), PublishJob.position
        )
    else:
        query = query.order_by(PublishJob.created_at.desc(), PublishJob.position)
    jobs = list(session.scalars(query.limit(limit).offset(offset)))
    return JobPage(items=_jobs_out(session, ctx, jobs), total=total, counts=counts)


def _snapshot_media(value: dict[str, Any] | None) -> SnapshotMedia | None:
    if not value:
        return None
    return SnapshotMedia(
        asset_id=uuid.UUID(value["asset_id"]), name=value["name"], media_type=value["media_type"]
    )


def get_job(session: Session, ctx: WorkspaceContext, job_id: uuid.UUID) -> JobDetail:
    job = _job(session, ctx, job_id)
    snap = session.get_one(PublicationSnapshot, job.snapshot_id)
    attempts = list(
        session.scalars(
            select(PublishAttempt).where(PublishAttempt.job_id == job.id).order_by(PublishAttempt.attempt_no)
        )
    )
    runner_names = accounts.runner_names(session, {a.runner_id for a in attempts if a.runner_id})
    base = _jobs_out(session, ctx, [job])[0]
    return JobDetail(
        **base.model_dump(),
        snapshot=SnapshotOut(
            id=snap.id,
            revision_id=snap.revision_id,
            revision_number=snap.revision_number,
            title=snap.title,
            text=snap.text,
            tags=list(snap.tags or []),
            format=snap.format,
            cover=_snapshot_media(snap.cover),
            images=[m for m in (_snapshot_media(i) for i in snap.images) if m],
            video=_snapshot_media(snap.video),
            options=dict(snap.options or {}),
            price=snap.price,
            post_text=_post_text(snap),
        ),
        attempts_detail=[
            AttemptOut(
                attempt_no=a.attempt_no,
                runner_name=runner_names.get(a.runner_id) if a.runner_id else None,
                phase=Phase(a.phase),
                outcome=a.outcome,
                message=a.message,
                step=a.step,
                receipt_url=a.receipt_url,
                exit_ip=a.exit_ip,
                started_at=a.started_at,
                ended_at=a.ended_at,
            )
            for a in attempts
        ],
    )


FACTS_LIMIT = 20_000
"""Most jobs (and attempts) one statistics request reads."""


def facts(
    session: Session,
    ctx: WorkspaceContext,
    *,
    since: datetime | None,
    until: datetime,
    platform: str | None = None,
    account_id: uuid.UUID | None = None,
) -> tuple[list[JobFact], list[AttemptFact]]:
    """Jobs last active in ``[since, until)`` (finished then, or created then and not finished),
    and the attempts that ended in it. For statistics: no post content is read."""
    when = func.coalesce(PublishJob.finished_at, PublishJob.created_at)
    conditions: list[Any] = [PublishJob.workspace_id == ctx.workspace_id, when < until]
    if since is not None:
        conditions.append(when >= since)
    if platform:
        conditions.append(PublishJob.platform == platform)
    if account_id:
        conditions.append(PublishJob.account_id == account_id)
    rows = session.execute(
        select(PublishJob, PublicationSnapshot.work_title, PublicationSnapshot.document_id)
        .join(PublicationSnapshot, PublicationSnapshot.id == PublishJob.snapshot_id)
        .where(*conditions)
        .order_by(when.desc())
        .limit(FACTS_LIMIT)
    ).all()
    jobs = [
        JobFact(
            id=job.id,
            work_id=job.work_id,
            work_title=title,
            document_id=document_id,
            account_id=job.account_id,
            account_name=job.account_name,
            platform=job.platform,
            status=JobStatus(job.status),
            completed_by=job.completed_by,
            message=job.message,
            created_at=job.created_at,
            finished_at=job.finished_at,
        )
        for job, title, document_id in rows
    ]

    ended: list[Any] = [
        PublishJob.workspace_id == ctx.workspace_id,
        PublishAttempt.outcome.is_not(None),
        PublishAttempt.ended_at.is_not(None),
        PublishAttempt.ended_at < until,
    ]
    if since is not None:
        ended.append(PublishAttempt.ended_at >= since)
    if platform:
        ended.append(PublishJob.platform == platform)
    if account_id:
        ended.append(PublishJob.account_id == account_id)
    attempt_rows = session.execute(
        select(PublishAttempt, PublishJob.account_id, PublishJob.platform)
        .join(PublishJob, PublishJob.id == PublishAttempt.job_id)
        .where(*ended)
        .order_by(PublishAttempt.ended_at.desc())
        .limit(FACTS_LIMIT)
    ).all()
    attempts = [
        AttemptFact(
            job_id=attempt.job_id,
            account_id=job_account,
            platform=job_platform,
            outcome=attempt.outcome or "",
            message=attempt.message,
            ended_at=attempt.ended_at or until,
        )
        for attempt, job_account, job_platform in attempt_rows
    ]
    return jobs, attempts


def _post_refs(session: Session, conditions: list[Any], limit: int | None = None) -> list[PostRef]:
    query = (
        select(
            PublishJob,
            PublicationSnapshot.work_title,
            PublicationSnapshot.document_id,
            PublicationSnapshot.title,
        )
        .join(PublicationSnapshot, PublicationSnapshot.id == PublishJob.snapshot_id)
        .where(*conditions)
        .order_by(func.coalesce(PublishJob.finished_at, PublishJob.created_at).desc())
    )
    if limit is not None:
        query = query.limit(limit)
    return [
        PostRef(
            job_id=job.id,
            workspace_id=job.workspace_id,
            platform=job.platform,
            account_id=job.account_id,
            account_name=job.account_name,
            work_id=job.work_id,
            work_title=work_title,
            document_id=document_id,
            title=title or work_title,
            status=JobStatus(job.status),
            post_id=job.post_id,
            post_url=job.post_url,
            receipt_url=job.receipt_url,
            finished_at=job.finished_at,
        )
        for job, work_title, document_id, title in session.execute(query).all()
    ]


def post_ref(session: Session, job_id: uuid.UUID) -> PostRef | None:
    """A job by ID, in any workspace: for the server's own work (metrics pulls). Pages use ``post_refs``."""
    refs = _post_refs(session, [PublishJob.id == job_id])
    return refs[0] if refs else None


def post_refs(session: Session, ctx: WorkspaceContext, job_ids: list[uuid.UUID]) -> dict[uuid.UUID, PostRef]:
    """The workspace's jobs among ``job_ids``; jobs of other workspaces are left out (R6)."""
    if not job_ids:
        return {}
    refs = _post_refs(session, [PublishJob.workspace_id == ctx.workspace_id, PublishJob.id.in_(set(job_ids))])
    return {r.job_id: r for r in refs}


PUBLISHED_LIMIT = 50_000
"""Most published jobs one metrics import matches against (newest first)."""


def published_posts(session: Session, ctx: WorkspaceContext) -> list[PostRef]:
    """Every published (succeeded) job of the workspace, newest first: what imported metrics match."""
    return _post_refs(
        session,
        [PublishJob.workspace_id == ctx.workspace_id, PublishJob.status == JobStatus.SUCCEEDED.value],
        PUBLISHED_LIMIT,
    )


def remember_post(
    session: Session, ctx: WorkspaceContext, job_id: uuid.UUID, *, post_id: str | None, post_url: str | None
) -> None:
    """Keep what a member confirmed about a post (its ID and link) where the job has none yet, so
    the next import recognises it by itself. Never overwrites what the platform reported."""
    job = _job(session, ctx, job_id)
    if post_id and not job.post_id:
        job.post_id = post_id[:512]
    if post_url and not job.post_url:
        job.post_url = post_url[:2048]


def unfinished_for_document(session: Session, ctx: WorkspaceContext, document_id: uuid.UUID) -> int:
    """Publications of a platform version that are still to finish: scheduled, queued, being
    published, or waiting for someone to confirm. Each publishes a snapshot, so it would go out
    even after the version is deleted."""
    return (
        session.scalar(
            select(func.count())
            .select_from(PublishJob)
            .join(PublicationSnapshot, PublicationSnapshot.id == PublishJob.snapshot_id)
            .where(
                PublishJob.workspace_id == ctx.workspace_id,
                PublicationSnapshot.document_id == document_id,
                PublishJob.status.in_([s.value for s in ACTIVE]),
            )
        )
        or 0
    )


def summary(session: Session, ctx: WorkspaceContext) -> PublishSummary:
    now = utcnow()
    counts = JobCounts(
        **{
            row[0]: row[1]
            for row in session.execute(
                select(PublishJob.status, func.count())
                .where(
                    PublishJob.workspace_id == ctx.workspace_id,
                    PublishJob.status.in_([s.value for s in ACTIVE]),
                )
                .group_by(PublishJob.status)
            )
        }
    )
    attention = session.scalar(
        select(func.count())
        .select_from(PublishJob)
        .where(PublishJob.workspace_id == ctx.workspace_id, _attention(now))
    )
    ready = session.scalar(
        select(func.count())
        .select_from(PublishJob)
        .where(
            PublishJob.workspace_id == ctx.workspace_id,
            PublishJob.status == JobStatus.AWAITING_CONFIRMATION.value,
            PublishJob.mode == PublishMode.SEMI.value,
            PublishJob.phase == Phase.MANUAL.value,
        )
    )
    start_of_day = now.astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    today = session.scalar(
        select(func.count())
        .select_from(PublishJob)
        .where(
            PublishJob.workspace_id == ctx.workspace_id,
            PublishJob.status == JobStatus.SUCCEEDED.value,
            PublishJob.finished_at >= start_of_day,
        )
    )
    upcoming = session.scalar(
        select(func.min(PublishJob.scheduled_at)).where(
            PublishJob.workspace_id == ctx.workspace_id,
            PublishJob.status == JobStatus.SCHEDULED.value,
            PublishJob.scheduled_at > now,
        )
    )
    return PublishSummary(
        counts=counts,
        attention=attention or 0,
        ready=ready or 0,
        today_succeeded=today or 0,
        next_scheduled_at=upcoming,
    )


# ---------------------------------------------------------------- member actions


def job_creator(session: Session, job_id: uuid.UUID) -> uuid.UUID | None:
    """The member who created a publishing job, if they are still around."""
    return session.scalar(select(PublishJob.created_by).where(PublishJob.id == job_id))


def _audit(
    session: Session,
    ctx: WorkspaceContext | None,
    action: str,
    job: PublishJob,
    actor: str | None = None,
    **details: Any,
) -> None:
    snap = session.get(PublicationSnapshot, job.snapshot_id)
    audit.record(
        session,
        ctx,
        action,
        workspace_id=job.workspace_id,
        actor=actor,
        target_type="job",
        target_id=job.id,
        target_label=(snap.title or snap.work_title) if snap else "",
        account_id=job.account_id,
        details={"platform": job.platform, "account": job.account_name, "attempt": job.attempts} | details,
    )


def _release(session: Session, job: PublishJob) -> None:
    if job.account_id is not None:
        accounts.release_lease(session, job.account_id, job.id)


def cancel(session: Session, ctx: WorkspaceContext, job_id: uuid.UUID) -> JobOut:
    job = _job(session, ctx, job_id)
    _acting(session, ctx, job)
    allowed = (JobStatus.QUEUED.value, JobStatus.SCHEDULED.value, JobStatus.AWAITING_CONFIRMATION.value)
    if job.status not in allowed:
        raise Conflict(
            "执行中的任务不能取消，等它结束后再处理"
            if job.status == JobStatus.RUNNING.value
            else "这条任务已经结束了",
            code="job_not_cancellable",
        )
    job.status = JobStatus.CANCELLED.value
    job.message = "已取消" + ("（可能已经发到平台，请到平台核对）" if _needs_review(job) else "")
    job.updated_at = job.finished_at = utcnow()
    _release(session, job)
    _audit(session, ctx, "publish.cancelled", job)
    session.flush()
    return _jobs_out(session, ctx, [job])[0]


def retry(session: Session, ctx: WorkspaceContext, job_id: uuid.UUID, data: JobRetryIn) -> JobOut:
    """Run the same snapshot again. A job that may have reached the platform needs the member to say
    which attempt they checked; an answer for an older attempt is refused."""
    job = _job(session, ctx, job_id)
    _acting(session, ctx, job)
    allowed = (JobStatus.FAILED.value, JobStatus.CANCELLED.value, JobStatus.AWAITING_CONFIRMATION.value)
    if job.status not in allowed:
        raise Conflict("这条任务现在不能重试", code="job_not_retryable")
    if job.account_id is None:
        raise Conflict("账号已删除，不能重试", code="account_deleted")
    if (_needs_review(job) or data.reviewed_attempt is not None) and data.reviewed_attempt != job.attempts:
        raise NeedsReview(job.attempts)
    job.status = JobStatus.QUEUED.value
    job.phase = Phase.READY.value
    job.scheduled_at = None
    job.reviewed_attempt = data.reviewed_attempt
    job.completed_by = None
    job.finished_at = None
    job.reason = job.reason_step = None
    job.message = "已重新排队"
    job.updated_at = utcnow()
    _release(session, job)
    _audit(session, ctx, "publish.retried", job, reviewed_attempt=data.reviewed_attempt)
    session.flush()
    return _jobs_out(session, ctx, [job])[0]


def confirm(session: Session, ctx: WorkspaceContext, job_id: uuid.UUID, data: ConfirmIn) -> JobOut:
    """A member checked the platform: the post is there (succeeded) or it is not (failed)."""
    job = _job(session, ctx, job_id)
    _acting(session, ctx, job)
    reviewable = job.status == JobStatus.AWAITING_CONFIRMATION.value or (
        job.status == JobStatus.CANCELLED.value and _needs_review(job)
    )
    if not reviewable:
        raise Conflict("这条任务不需要核对", code="job_not_reviewable")
    if data.reviewed_attempt is not None and data.reviewed_attempt != job.attempts:
        raise NeedsReview(job.attempts)
    now = utcnow()
    if data.published:
        job.status = JobStatus.SUCCEEDED.value
        job.phase = Phase.CONFIRMED.value
        job.completed_by = "user"
        job.receipt_url = data.url or job.receipt_url
        job.message = "已人工确认发布"
        if job.account_id:
            accounts.job_finished(session, job.account_id, succeeded=True)
    else:
        job.status = JobStatus.FAILED.value
        job.phase = Phase.READY.value
        job.message = "已核对：平台上没有这条，可以重试"
    job.reviewed_attempt = job.attempts
    job.updated_at = job.finished_at = now
    _release(session, job)
    _audit(session, ctx, "publish.confirmed", job, published=data.published)
    session.flush()
    return _jobs_out(session, ctx, [job])[0]


def reschedule(session: Session, ctx: WorkspaceContext, job_id: uuid.UUID, data: RescheduleIn) -> JobOut:
    job = _job(session, ctx, job_id)
    _acting(session, ctx, job)
    if job.status not in (JobStatus.QUEUED.value, JobStatus.SCHEDULED.value):
        raise Conflict("只有还没开始的任务可以改时间", code="job_not_reschedulable")
    now = utcnow()
    at = _aware(data.scheduled_at) if data.scheduled_at else None
    if at is not None and at < now - timedelta(minutes=1):
        raise AppError("发布时间已经过去了，请选择以后的时间", code="start_in_past")
    if at is not None and at > now + MAX_AHEAD:
        raise AppError("发布时间最多安排在一年以内", code="start_too_far")
    job.scheduled_at = at
    job.status = (JobStatus.SCHEDULED if at else JobStatus.QUEUED).value
    job.updated_at = now
    _audit(session, ctx, "publish.rescheduled", job, scheduled_at=at.isoformat() if at else None)
    session.flush()
    return _jobs_out(session, ctx, [job])[0]


def waiting_for_finish(session: Session, ctx: WorkspaceContext, job_id: uuid.UUID) -> uuid.UUID:
    """The account of a job a member may open in the browser to finish by hand."""
    job = _job(session, ctx, job_id)
    _acting(session, ctx, job)
    if job.status != JobStatus.AWAITING_CONFIRMATION.value or job.account_id is None:
        raise Conflict("这条任务不在等待人工处理", code="job_not_waiting")
    return job.account_id


def stop_for_account(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> int:
    """Before an account is deleted: refuse while a job runs or waits for review, cancel the rest."""
    busy = session.scalar(
        select(func.count())
        .select_from(PublishJob)
        .where(
            PublishJob.account_id == account_id,
            PublishJob.status.in_([JobStatus.RUNNING.value, JobStatus.AWAITING_CONFIRMATION.value]),
        )
    )
    if busy:
        raise Conflict(
            "这个账号还有执行中或待核对的发布任务，处理完后才能删除", code="account_has_active_jobs"
        )
    jobs = list(
        session.scalars(
            select(PublishJob).where(
                PublishJob.account_id == account_id,
                PublishJob.status.in_([JobStatus.QUEUED.value, JobStatus.SCHEDULED.value]),
            )
        )
    )
    now = utcnow()
    for job in jobs:
        job.status = JobStatus.CANCELLED.value
        job.message = "账号已删除"
        job.updated_at = job.finished_at = now
        _audit(session, ctx, "publish.cancelled", job, reason="account_deleted")
    session.flush()
    return len(jobs)


# ---------------------------------------------------------------- runner side


def _media_file(value: dict[str, Any] | None) -> MediaFile | None:
    if not value:
        return None
    return MediaFile(sha256=value["sha256"], name=value["name"], media_type=value["media_type"])


def environment_spec(session: Session, account_id: uuid.UUID, box: SecretBox) -> EnvironmentSpec:
    env = accounts.environment_for(session, account_id)
    proxy = accounts.proxy_for_runner(session, env.proxy_id, box)
    return EnvironmentSpec(
        id=env.id,
        locale=env.locale,
        timezone=env.timezone,
        viewport_width=env.viewport_width,
        viewport_height=env.viewport_height,
        proxy=ProxySettings(**proxy) if proxy else None,
    )


def claim(
    session: Session,
    runner_id: uuid.UUID,
    *,
    box: SecretBox,
    check_url: str,
    busy_environments: set[uuid.UUID] | frozenset[uuid.UUID] = frozenset(),
) -> PublishTask | None:
    """The next due job on an account this runner holds. Takes the account's lease (R1)."""
    candidates_accounts = accounts.dispatchable_accounts(session, runner_id)
    if not candidates_accounts:
        return None
    now = utcnow()
    candidates = list(
        session.scalars(
            select(PublishJob)
            .where(PublishJob.account_id.in_(candidates_accounts), _due(now), _platform_open())
            .order_by(func.coalesce(PublishJob.scheduled_at, PublishJob.created_at), PublishJob.position)
            .limit(20)
        )
    )
    for job in candidates:
        account = accounts.account_row(session, job.account_id) if job.account_id else None
        if account is None:
            continue
        env = accounts.environment_for(session, account.id)
        if env.id in busy_environments:
            continue
        attempt = _begin(session, job, account.id, runner_id, now)
        if attempt is None:
            continue
        return PublishTask(
            job_id=job.id,
            attempt_id=attempt.id,
            attempt_no=attempt.attempt_no,
            platform=job.platform,
            account_id=account.id,
            account_name=account.name,
            environment=environment_spec(session, account.id, box),
            post=_post_spec(session, job),
            check_url=check_url,
        )
    return None


def _due(now: datetime) -> Any:
    return or_(
        PublishJob.status == JobStatus.QUEUED.value,
        and_(PublishJob.status == JobStatus.SCHEDULED.value, PublishJob.scheduled_at <= now),
    )


def _platform_open() -> Any:
    """The job's platform is not paused in its workspace."""
    return ~exists().where(
        PlatformQueue.workspace_id == PublishJob.workspace_id,
        PlatformQueue.platform == PublishJob.platform,
        PlatformQueue.resumed_at.is_(None),
    )


def _begin(
    session: Session, job: PublishJob, account_id: uuid.UUID, runner_id: uuid.UUID | None, now: datetime
) -> PublishAttempt | None:
    """Take the account's lease and start a new attempt (R1), or None when someone else got there."""
    account = accounts.account_row(session, account_id)
    if account is None:
        return None
    if not accounts.acquire_lease(session, account, LeaseHolder.JOB, job.id, runner_id=runner_id):
        return None
    claimed = session.execute(
        update(PublishJob)
        .where(PublishJob.id == job.id, PublishJob.status == job.status)
        .values(
            status=JobStatus.RUNNING.value,
            phase=Phase.READY.value,
            attempts=PublishJob.attempts + 1,
            message="执行中",
            reason=None,
            reason_step=None,
            updated_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:  # type: ignore[attr-defined]
        accounts.release_lease(session, account.id, job.id)
        return None
    session.refresh(job)
    attempt = PublishAttempt(job_id=job.id, attempt_no=job.attempts, runner_id=runner_id, started_at=now)
    session.add(attempt)
    session.flush()
    return attempt


def _post_spec(session: Session, job: PublishJob) -> PostSpec:
    snap = session.get_one(PublicationSnapshot, job.snapshot_id)
    return PostSpec(
        format=snap.format,
        title=snap.title,
        text=snap.text,
        tags=list(snap.tags or []),
        cover=_media_file(snap.cover),
        images=[m for m in (_media_file(i) for i in snap.images) if m],
        video=_media_file(snap.video),
        options=dict(snap.options or {}),
        price=snap.price,
        hold=job.mode == PublishMode.SEMI.value,
    )


def claim_official(
    session: Session, exclude: set[uuid.UUID] | frozenset[uuid.UUID] = frozenset()
) -> OfficialTask | None:
    """The next due job on an account that publishes through an official API. The server runs it
    itself; the lease (R1) and attempts work as for runners, with no runner on the attempt."""
    ready = accounts.official_dispatchable(session, platforms.official_ids())
    ready = [a for a in ready if a not in exclude]
    if not ready:
        return None
    now = utcnow()
    candidates = list(
        session.scalars(
            select(PublishJob)
            .where(PublishJob.account_id.in_(ready), _due(now), _platform_open())
            .order_by(func.coalesce(PublishJob.scheduled_at, PublishJob.created_at), PublishJob.position)
            .limit(20)
        )
    )
    for job in candidates:
        if job.account_id is None:
            continue
        attempt = _begin(session, job, job.account_id, None, now)
        if attempt is None:
            continue
        return OfficialTask(
            job_id=job.id,
            attempt_id=attempt.id,
            attempt_no=attempt.attempt_no,
            platform=job.platform,
            account_id=job.account_id,
            workspace_id=job.workspace_id,
            post=_post_spec(session, job),
        )
    return None


def _end_attempt(attempt: PublishAttempt, outcome: str, message: str, now: datetime) -> None:
    attempt.outcome = outcome
    attempt.message = message[:500]
    attempt.ended_at = now


def report(session: Session, runner_id: uuid.UUID, attempt_id: uuid.UUID, data: Report) -> Ack:
    """Apply a runner's report. Reports for another attempt, or from another runner, are dropped."""
    attempt = session.get(PublishAttempt, attempt_id)
    if attempt is None or attempt.runner_id != runner_id or attempt.attempt_no != data.attempt_no:
        return Ack(ok=False, stop=True, message="unknown attempt")
    job = session.get(PublishJob, attempt.job_id)
    if job is None or job.attempts != data.attempt_no or job.status != JobStatus.RUNNING.value:
        return Ack(ok=False, stop=True, message="attempt superseded")
    runner = accounts.get_runner(session, runner_id)
    return _apply(session, attempt, job, data, f"执行节点「{runner.name}」")


def official_report(session: Session, attempt_id: uuid.UUID, data: Report, *, definite: bool = False) -> Ack:
    """The server's own report for a job it publishes through an official API. ``definite``: the
    platform answered that nothing was published (it refused the post or the authorization), so it
    is a plain failure, or a wait for re-authorizing, even after submitting."""
    attempt = session.get(PublishAttempt, attempt_id)
    if attempt is None or attempt.runner_id is not None or attempt.attempt_no != data.attempt_no:
        return Ack(ok=False, stop=True, message="unknown attempt")
    job = session.get(PublishJob, attempt.job_id)
    if job is None or job.attempts != data.attempt_no or job.status != JobStatus.RUNNING.value:
        return Ack(ok=False, stop=True, message="attempt superseded")
    if definite and data.state in (ReportState.FAILED, ReportState.LOGGED_OUT):
        job.phase = attempt.phase = Phase.READY.value
    return _apply(session, attempt, job, data, f"{platforms.platform_name(job.platform)}官方接口")


def _apply(session: Session, attempt: PublishAttempt, job: PublishJob, data: Report, actor: str) -> Ack:
    now = utcnow()
    job.updated_at = now
    message = data.message.strip()[:500]
    state = data.state
    submitted = job.phase == Phase.SUBMITTING.value

    if state == ReportState.CHECKING:
        attempt.exit_ip = data.exit_ip
        if job.account_id is None:
            return Ack(ok=True)
        changed, block = accounts.exit_seen(session, job.account_id, data.exit_ip, data.exit_location)
        if block:
            env = accounts.environment_for(session, job.account_id)
            text = (
                f"代理出口从 {env.previous_exit_ip} 变成了 {env.exit_ip}，已按设置停止发布。确认新出口后重试"
            )
            job.status = JobStatus.FAILED.value
            job.message = text
            job.finished_at = now
            _end_attempt(attempt, "blocked", text, now)
            _release(session, job)
            _audit(session, None, "publish.failed", job, actor=actor, reason="exit_changed")
            return Ack(ok=False, stop=True, message=text)
        if changed:
            job.message = f"注意：代理出口变成了 {data.exit_ip}"
        return Ack(ok=True)

    if state == ReportState.RUNNING:
        if message:
            job.message = message
        return Ack(ok=True)

    if state == ReportState.SUBMITTING and job.mode == PublishMode.SEMI.value:
        # A semi-automatic post is published by a member, never by the runner. Nothing was
        # clicked yet: leave it to the member like a filled-in post.
        job.status = JobStatus.AWAITING_CONFIRMATION.value
        job.phase = attempt.phase = Phase.MANUAL.value
        job.message = "执行节点要点发布，已被拦下，没有发出。点「重新填写」再填一次，或打开浏览器自己发布"
        _end_attempt(attempt, ReportState.NEEDS_ATTENTION.value, job.message, now)
        _audit(session, None, "publish.unknown", job, actor=actor, state="held")
        return Ack(ok=False, stop=True, message="半自动任务由成员在平台上发布")

    if state == ReportState.SUBMITTING:
        job.phase = attempt.phase = Phase.SUBMITTING.value
        job.message = message or "正在提交到平台"
        _audit(session, None, "publish.submitting", job, actor=actor)
        return Ack(ok=True)

    if state == ReportState.SUCCEEDED:
        job.status = JobStatus.SUCCEEDED.value
        job.phase = attempt.phase = Phase.CONFIRMED.value
        job.completed_by = "platform"
        job.receipt_url = data.receipt_url
        if data.post_id:
            # An official API answered with the post itself: its ID, and the receipt is its link.
            job.post_id = data.post_id
            job.post_url = data.receipt_url
        job.message = message or "发布成功"
        job.finished_at = now
        _end_attempt(attempt, "succeeded", job.message, now)
        attempt.receipt_url = data.receipt_url
        _release(session, job)
        if job.account_id:
            accounts.job_finished(session, job.account_id, succeeded=True)
        _audit(session, None, "publish.succeeded", job, actor=actor, receipt_url=data.receipt_url)
        return Ack(ok=True, stop=True)

    if state == ReportState.LOGGED_OUT and not submitted:
        # Nothing was submitted: wait for the account to sign in again, then run by itself.
        job.status = JobStatus.QUEUED.value
        job.message = (
            "账号授权已失效，重新授权后自动继续"
            if platforms.is_official(job.platform)
            else "账号登录已失效，重新登录后自动继续"
        )
        _end_attempt(attempt, "logged_out", message or job.message, now)
        _release(session, job)
        if job.account_id:
            accounts.login_lost(session, job.account_id, message or "发布时发现账号未登录", actor=actor)
        return Ack(ok=True, stop=True)

    if state == ReportState.PAGE_CHANGED and not submitted:
        # The platform's page is not what the adapter knows, and nothing was sent: a plain failure,
        # safe to retry once the adapter is updated. Repeated on several accounts, the platform's
        # queue pauses.
        step = " ".join((data.step or "").split())[:80] or "未知步骤"
        job.status = JobStatus.FAILED.value
        job.reason = JobReason.PAGE_CHANGED.value
        job.reason_step = step
        job.message = f"平台页面变了：{step}。没有发出，平台适配更新后可以重试"
        job.finished_at = now
        _end_attempt(attempt, ReportState.PAGE_CHANGED.value, message or job.message, now)
        attempt.step = step
        _release(session, job)
        paused = job.account_id is not None and accounts.job_finished(
            session, job.account_id, succeeded=False, reason=job.message
        )
        _audit(
            session,
            None,
            "publish.failed",
            job,
            actor=actor,
            reason=job.message,
            code=JobReason.PAGE_CHANGED.value,
            step=step,
            paused=paused,
        )
        _watch_platform(session, job, step, now)
        return Ack(ok=True, stop=True)

    if state == ReportState.FAILED and not submitted:
        job.status = JobStatus.FAILED.value
        job.message = message or "发布失败"
        job.finished_at = now
        _end_attempt(attempt, "failed", job.message, now)
        _release(session, job)
        paused = job.account_id is not None and accounts.job_finished(
            session, job.account_id, succeeded=False, reason=job.message
        )
        _audit(session, None, "publish.failed", job, actor=actor, reason=job.message, paused=paused)
        return Ack(ok=True, stop=True)

    # needs_attention, challenge, or anything that ends after submitting: a person decides (R4).
    if state == ReportState.CHALLENGE and job.account_id is not None:
        accounts.platform_challenge(session, job.account_id, message or "平台要求验证")
    job.status = JobStatus.AWAITING_CONFIRMATION.value
    if submitted:
        job.phase = Phase.UNKNOWN.value if state != ReportState.NEEDS_ATTENTION else Phase.SUBMITTING.value
        job.message = (message or "已点击发布，但没有看到平台的成功提示") + "。请到平台核对是否已经发出"
    else:
        job.phase = Phase.MANUAL.value
        job.message = message or (SEMI_READY if job.mode == PublishMode.SEMI.value else "需要你在平台上处理")
    attempt.phase = job.phase
    _end_attempt(attempt, state.value, job.message, now)
    # The lease stays with the job until a member has looked at it.
    ready = job.mode == PublishMode.SEMI.value and state == ReportState.NEEDS_ATTENTION and not submitted
    _audit(
        session, None, "publish.ready" if ready else "publish.unknown", job, actor=actor, state=state.value
    )
    return Ack(ok=True, stop=True)


def _interrupt(session: Session, job: PublishJob, message: str, actor: str) -> None:
    """A running attempt lost its runner. It may have submitted (unless it never got that far)."""
    now = utcnow()
    submitted = job.phase != Phase.READY.value
    job.status = JobStatus.AWAITING_CONFIRMATION.value
    if submitted:
        job.phase = Phase.UNKNOWN.value
        job.message = f"{message}，结果未知。请到平台核对是否已经发出"
    else:
        job.message = f"{message}，当时还没有提交到平台，可以直接重试"
    job.updated_at = now
    attempt = session.scalar(
        select(PublishAttempt).where(
            PublishAttempt.job_id == job.id, PublishAttempt.attempt_no == job.attempts
        )
    )
    if attempt is not None and attempt.ended_at is None:
        attempt.phase = job.phase
        _end_attempt(attempt, "interrupted", job.message, now)
    _audit(session, None, "publish.unknown", job, actor=actor, state="interrupted")


def recover_after_restart(session: Session, runner_ids: Collection[uuid.UUID] | None = None) -> int:
    """Every job still running when the server stopped becomes awaiting confirmation (R4). With
    ``runner_ids``, only the jobs that ran in the stopped process: on those runners, or published by
    the server itself through an official API."""
    query = select(PublishJob).where(PublishJob.status == JobStatus.RUNNING.value)
    if runner_ids is not None:
        query = query.join(
            PublishAttempt,
            and_(PublishAttempt.job_id == PublishJob.id, PublishAttempt.attempt_no == PublishJob.attempts),
        ).where(or_(PublishAttempt.runner_id.is_(None), PublishAttempt.runner_id.in_(list(runner_ids))))
    jobs = list(session.scalars(query))
    for job in jobs:
        _interrupt(session, job, "上次执行时服务重启了", "系统")
    session.flush()
    return len(jobs)


def accounts_scheduled_between(session: Session, start: datetime, end: datetime) -> set[uuid.UUID]:
    """Accounts with a post scheduled in ``[start, end]`` (for login checks before posting)."""
    return {
        account_id
        for account_id in session.scalars(
            select(PublishJob.account_id).where(
                PublishJob.status == JobStatus.SCHEDULED.value,
                PublishJob.scheduled_at >= start,
                PublishJob.scheduled_at <= end,
            )
        )
        if account_id is not None
    }


def sweep_lost(session: Session) -> int:
    """Running jobs whose runner went silent, or that stopped reporting, become awaiting confirmation."""
    now = utcnow()
    count = 0
    for job, runner_id in session.execute(
        select(PublishJob, PublishAttempt.runner_id)
        .join(
            PublishAttempt,
            and_(PublishAttempt.job_id == PublishJob.id, PublishAttempt.attempt_no == PublishJob.attempts),
        )
        .where(PublishJob.status == JobStatus.RUNNING.value)
    ):
        if runner_id is None:
            # Published by the server itself through an official API: only a stalled attempt counts.
            if now - job.updated_at > STUCK:
                _interrupt(session, job, "执行超过 30 分钟没有进展", "系统")
                count += 1
            continue
        seen = accounts.runner_last_seen(session, runner_id)
        if seen is None or now - seen > LOST_RUNNER:
            _interrupt(session, job, "执行节点失去联系", "系统")
            count += 1
        elif now - job.updated_at > STUCK:
            _interrupt(session, job, "执行超过 30 分钟没有进展", "系统")
            count += 1
    session.flush()
    return count


# ---------------------------------------------------------------- history from another system

HISTORY_STATUSES = {
    JobStatus.SUCCEEDED,
    JobStatus.FAILED,
    JobStatus.CANCELLED,
    JobStatus.AWAITING_CONFIRMATION,
}
_HISTORY_BATCHES = uuid.UUID("0193a2f0-6a8e-7c3d-9b1e-4c5d6e7f8a9b")


def import_history(session: Session, ctx: WorkspaceContext, item: HistoryIn) -> uuid.UUID:
    """Record a job that ran elsewhere, with what it sent. Nothing is queued: a job still waiting
    for a person is recorded as awaiting confirmation, so they check the platform first (R4)."""
    if item.status not in HISTORY_STATUSES:
        raise AppError("只能导入已经结束或等待核对的发布任务", code="history_status")
    wanted = [*item.image_asset_ids, *filter(None, [item.cover_asset_id, item.video_asset_id])]
    refs = media.resolve_assets(session, ctx.workspace_id, wanted)
    snapshot = PublicationSnapshot(
        workspace_id=ctx.workspace_id,
        work_title=item.work_title[:200],
        platform=item.platform,
        format=item.format,
        title=item.title[:200],
        text=item.text,
        cover=_media(refs[item.cover_asset_id]) if item.cover_asset_id else None,
        images=[_media(refs[i]) for i in item.image_asset_ids],
        video=_media(refs[item.video_asset_id]) if item.video_asset_id else None,
        options={k: v for k, v in item.options.items() if k in OPTION_KEYS and v and v != "default"},
        price=item.price or None,
        created_by=ctx.user.id,
        created_at=item.created_at,
    )
    session.add(snapshot)
    session.flush()
    media.set_references(session, ctx.workspace_id, HolderType.SNAPSHOT, snapshot.id, list(refs.values()))
    finished = item.status != JobStatus.AWAITING_CONFIRMATION
    job = PublishJob(
        workspace_id=ctx.workspace_id,
        batch_id=uuid.uuid5(_HISTORY_BATCHES, f"{ctx.workspace_id}:{item.batch_key}"),
        position=item.position,
        snapshot_id=snapshot.id,
        account_id=item.account_id,
        account_name=item.account_name[:80],
        platform=item.platform,
        status=item.status.value,
        phase=item.phase.value,
        scheduled_at=item.scheduled_at,
        attempts=item.attempts,
        completed_by=item.completed_by if item.status == JobStatus.SUCCEEDED else None,
        message=item.message[:500],
        created_by=ctx.user.id,
        created_at=item.created_at,
        updated_at=item.updated_at,
        finished_at=item.updated_at if finished else None,
    )
    session.add(job)
    session.flush()
    return job.id


# ---------------------------------------------------------------- platform queues


def _paused(session: Session, workspace_id: uuid.UUID) -> dict[str, PlatformQueue]:
    return {
        q.platform: q
        for q in session.scalars(
            select(PlatformQueue).where(
                PlatformQueue.workspace_id == workspace_id, PlatformQueue.resumed_at.is_(None)
            )
        )
    }


def _platform_attempts(workspace_id: uuid.UUID, platform: str, *columns: Any) -> Any:
    return (
        select(*columns)
        .select_from(PublishAttempt)
        .join(PublishJob, PublishJob.id == PublishAttempt.job_id)
        .where(PublishJob.workspace_id == workspace_id, PublishJob.platform == platform)
    )


def page_changes(
    session: Session, workspace_id: uuid.UUID, platform: str, now: datetime
) -> list[tuple[uuid.UUID | None, str | None]]:
    """The platform's page changes (account, step) that count towards pausing its queue: definite
    ones (before submitting) within ``PAGE_CHANGE_WINDOW``, after its last successful post and its
    last resume."""
    since = now - PAGE_CHANGE_WINDOW
    succeeded = session.scalar(
        _platform_attempts(workspace_id, platform, PublishAttempt.ended_at)
        .where(PublishAttempt.outcome == "succeeded", PublishAttempt.ended_at > since)
        .order_by(PublishAttempt.ended_at.desc())
        .limit(1)
    )
    queue = session.get(PlatformQueue, (workspace_id, platform))
    for later in (succeeded, queue.resumed_at if queue else None):
        if later is not None and later > since:
            since = later
    rows = session.execute(
        _platform_attempts(workspace_id, platform, PublishJob.account_id, PublishAttempt.step).where(
            PublishAttempt.outcome == ReportState.PAGE_CHANGED.value,
            PublishAttempt.phase == Phase.READY.value,
            PublishAttempt.ended_at > since,
        )
    ).all()
    return [(row.account_id, row.step) for row in rows]


def _watch_platform(session: Session, job: PublishJob, step: str, now: datetime) -> bool:
    """After a page change: pause the platform's queue in the job's workspace when the page changed
    often enough, on enough accounts (``PAGE_CHANGES_BEFORE_PAUSE``). True if it paused now; the
    pause is recorded once, and the admins hear of it once (notifications)."""
    queue = session.get(PlatformQueue, (job.workspace_id, job.platform))
    if queue is not None and queue.resumed_at is None:
        return False
    session.flush()
    found = page_changes(session, job.workspace_id, job.platform, now)
    hit = {account_id for account_id, _ in found if account_id is not None}
    if len(found) < PAGE_CHANGES_BEFORE_PAUSE or len(hit) < PAGE_CHANGE_ACCOUNTS:
        return False
    name = platforms.platform_name(job.platform)
    hours = int(PAGE_CHANGE_WINDOW.total_seconds() // 3600)
    message = (
        f"平台页面变了：{step}。{hours} 小时内 {len(hit)} 个账号的 {len(found)} 次发布停在了平台页面上，"
        f"已暂停{name}的发布队列。排队的发布会等着，适配更新后点「恢复」"
    )[:300]
    if not _pause(
        session, job.workspace_id, job.platform, PauseReason.PAGE_CHANGED, message, step, None, now
    ):
        return False
    audit.record(
        session,
        None,
        "publish.platform_paused",
        workspace_id=job.workspace_id,
        actor="风控",
        target_type="platform",
        target_label=name,
        details={
            "platform": job.platform,
            "code": PauseReason.PAGE_CHANGED.value,
            "step": step,
            "steps": sorted({s for _, s in found if s}),
            "reports": len(found),
            "accounts": len(hit),
            "message": message,
        },
    )
    return True


def _pause(
    session: Session,
    workspace_id: uuid.UUID,
    platform: str,
    reason: PauseReason,
    message: str,
    step: str | None,
    user_id: uuid.UUID | None,
    now: datetime,
) -> bool:
    """Pause the platform's queue unless it is paused already. True if this call paused it (two
    reports at once pause it once)."""
    values: dict[str, Any] = {
        "reason": reason.value,
        "message": message[:300],
        "step": step,
        "paused_by": user_id,
        "paused_at": now,
        "resumed_at": None,
    }
    key = (workspace_id, platform)
    queue = session.get(PlatformQueue, key)
    if queue is None:
        try:
            with session.begin_nested():
                session.add(PlatformQueue(workspace_id=workspace_id, platform=platform, **values))
            return True
        except IntegrityError:  # paused at the same moment by another report
            queue = session.get(PlatformQueue, key)
    if queue is None or queue.resumed_at is None:
        return False
    paused = session.execute(
        update(PlatformQueue)
        .where(
            PlatformQueue.workspace_id == workspace_id,
            PlatformQueue.platform == platform,
            PlatformQueue.resumed_at.is_not(None),
        )
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    session.expire(queue)
    return paused.rowcount == 1  # type: ignore[attr-defined]


def _pauses_out(
    session: Session, workspace_id: uuid.UUID, rows: list[PlatformQueue]
) -> list[PlatformPauseOut]:
    if not rows:
        return []
    names = identity.display_names(session, [r.paused_by for r in rows])
    waiting = dict(
        session.execute(
            select(PublishJob.platform, func.count())
            .where(
                PublishJob.workspace_id == workspace_id,
                PublishJob.platform.in_([r.platform for r in rows]),
                PublishJob.status.in_([JobStatus.QUEUED.value, JobStatus.SCHEDULED.value]),
            )
            .group_by(PublishJob.platform)
        ).all()
    )
    return [
        PlatformPauseOut(
            platform=r.platform,
            platform_name=platforms.platform_name(r.platform),
            reason=PauseReason(r.reason)
            if r.reason in PauseReason._value2member_map_
            else PauseReason.MANUAL,
            step=r.step,
            message=r.message,
            paused_at=r.paused_at,
            paused_by_name=names.get(r.paused_by) if r.paused_by else None,
            waiting=waiting.get(r.platform, 0),
        )
        for r in sorted(rows, key=lambda q: q.paused_at)
    ]


def list_pauses(session: Session, ctx: WorkspaceContext) -> list[PlatformPauseOut]:
    """The platforms whose publishing queue is paused in this workspace."""
    return _pauses_out(session, ctx.workspace_id, list(_paused(session, ctx.workspace_id).values()))


def pause_platform(
    session: Session, ctx: WorkspaceContext, platform: str, data: PlatformPauseIn
) -> PlatformPauseOut:
    """An admin pauses a platform's queue (its page changed, the platform is down…). Already paused:
    nothing changes."""
    platforms.platform(platform)
    name = platforms.platform_name(platform)
    message = data.reason.strip() or f"管理员暂停了{name}的发布队列"
    if _pause(session, ctx.workspace_id, platform, PauseReason.MANUAL, message, None, ctx.user.id, utcnow()):
        audit.record(
            session,
            ctx,
            "publish.platform_paused",
            target_type="platform",
            target_label=name,
            details={"platform": platform, "code": PauseReason.MANUAL.value, "message": message},
        )
        session.flush()
    queue = session.get_one(PlatformQueue, (ctx.workspace_id, platform))
    return _pauses_out(session, ctx.workspace_id, [queue])[0]


def resume_platform(session: Session, ctx: WorkspaceContext, platform: str) -> None:
    """An admin resumes a platform's queue: its due jobs start again. Page changes from before no
    longer count towards the next pause. Not paused: nothing changes."""
    platforms.platform(platform)
    queue = session.get(PlatformQueue, (ctx.workspace_id, platform))
    if queue is None or queue.resumed_at is not None:
        return
    [out] = _pauses_out(session, ctx.workspace_id, [queue])
    queue.resumed_at = utcnow()
    audit.record(
        session,
        ctx,
        "publish.platform_resumed",
        target_type="platform",
        target_label=out.platform_name,
        details={
            "platform": platform,
            "code": out.reason.value,
            "paused_at": out.paused_at.isoformat(),
            "waiting": out.waiting,
        },
    )
    session.flush()
