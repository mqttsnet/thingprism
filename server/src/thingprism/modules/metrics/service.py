"""平台数据: metrics of published posts (views, likes, comments, shares, saves), each value with
where it came from.

Values are only ever appended (``post_metrics``) from three sources: the platform's official API,
a table a member exported from the platform and imported, or a number typed in by hand. Pages show
the latest observation per post and metric, with its source and time. Nothing is estimated or
filled in: a metric without a value stays "未接入". Platform pages are never scraped.

Official pulls follow a schedule per post (``metric_pulls``): 1 hour, 24 hours, 72 hours, 7 days
and 30 days after publishing. The ``channels`` module runs them, since it holds the tokens.

Imported rows are matched to publish jobs by the post's ID or link. Only a single match is attached
by itself; several matches, or a job found by its title only, wait for a member to choose.
"""

import re
import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict, Forbidden, NotFound
from thingprism.integrations import official
from thingprism.modules.accounts import service as accounts
from thingprism.modules.audit import service as audit
from thingprism.modules.identity import service as identity
from thingprism.modules.platforms import service as platforms
from thingprism.modules.publishing import service as publishing
from thingprism.modules.publishing.schemas import JobStatus, PostRef
from thingprism.modules.workspace.schemas import ROLE_RANK, Role
from thingprism.modules.workspace.service import WorkspaceContext

from .models import MetricPull, PostMetric
from .schemas import (
    METRIC_LABELS,
    ImportIn,
    ImportResult,
    ImportRow,
    ImportRowResult,
    JobMetrics,
    ManualIn,
    Metric,
    MetricPoint,
    MetricRecord,
    MetricSum,
    PostBrief,
    PullTask,
    RowStatus,
    Source,
)

CHECKPOINTS = (
    timedelta(hours=1),
    timedelta(hours=24),
    timedelta(hours=72),
    timedelta(days=7),
    timedelta(days=30),
)
"""When, after publishing, the official API is read."""
LEASE = timedelta(minutes=10)
"""A claimed pull is not handed out again for this long (another server may be running it)."""
RETRY = timedelta(minutes=15)
"""After the platform could not be reached."""
GIVE_UP = CHECKPOINTS[-1] + timedelta(days=1)
REFRESH_GAP = timedelta(minutes=5)
"""「从平台更新」 asks the platform at most this often per post."""
HISTORY = 200
CHUNK = 500
CANDIDATES = 10
FUTURE_SLACK = timedelta(minutes=5)


class InvalidInput(AppError):
    status = 422
    code = "invalid_input"


class NotPublished(AppError):
    status = 422
    code = "job_not_published"


class MetricsNotConnected(AppError):
    status = 422
    code = "metrics_not_connected"


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def reads(platform: str) -> list[Metric]:
    """Metrics the platform's official API gives ThingPrism; empty when not connected."""
    if not platforms.is_official(platform):
        return []
    cls = official.CONNECTORS.get(platform)
    return [Metric(m) for m in cls.metrics_read] if cls else []


# ---------------------------------------------------------------- reading


def latest(
    session: Session, workspace_id: uuid.UUID, job_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, dict[Metric, MetricPoint]]:
    """The newest observation of each metric of each job (of this workspace), whatever its source."""
    ids = list(set(job_ids))
    known = {m.value for m in Metric}
    out: dict[uuid.UUID, dict[Metric, MetricPoint]] = defaultdict(dict)
    for start in range(0, len(ids), CHUNK):
        rank = (
            func.row_number()
            .over(
                partition_by=(PostMetric.job_id, PostMetric.metric),
                order_by=(PostMetric.observed_at.desc(), PostMetric.created_at.desc(), PostMetric.id.desc()),
            )
            .label("rank")
        )
        ranked = (
            select(
                PostMetric.job_id,
                PostMetric.metric,
                PostMetric.value,
                PostMetric.source,
                PostMetric.observed_at,
                rank,
            )
            .where(PostMetric.workspace_id == workspace_id, PostMetric.job_id.in_(ids[start : start + CHUNK]))
            .subquery()
        )
        for row in session.execute(select(ranked).where(ranked.c.rank == 1)):
            if row.metric not in known:
                continue
            metric = Metric(row.metric)
            out[row.job_id][metric] = MetricPoint(
                metric=metric, value=row.value, source=Source(row.source), observed_at=_aware(row.observed_at)
            )
    return dict(out)


def sums(posts: Iterable[dict[Metric, MetricPoint]]) -> list[MetricSum]:
    """Each metric summed over the posts that have a value for it, with the sample size."""
    posts = list(posts)
    out = []
    for metric in Metric:
        points = [p[metric] for p in posts if metric in p]
        out.append(
            MetricSum(
                metric=metric,
                label=METRIC_LABELS[metric],
                value=sum(p.value for p in points) if points else None,
                posts=len(points),
                sources=sorted({p.source for p in points}, key=list(Source).index),
                latest_at=max((p.observed_at for p in points), default=None),
            )
        )
    return out


def _ref(session: Session, ctx: WorkspaceContext, job_id: uuid.UUID) -> PostRef:
    ref = publishing.post_refs(session, ctx, [job_id]).get(job_id)
    if ref is None:
        raise NotFound("发布任务不存在")
    return ref


def _can_edit(session: Session, ctx: WorkspaceContext, ref: PostRef) -> bool:
    if ROLE_RANK[ctx.role] < ROLE_RANK[Role.OPERATOR]:
        return False
    allowed = accounts.granted_ids(session, ctx)
    return allowed is None or (ref.account_id is not None and ref.account_id in allowed)


def _editable(session: Session, ctx: WorkspaceContext, ref: PostRef) -> None:
    if not _can_edit(session, ctx, ref):
        raise Forbidden("你没有使用这个账号的权限，请联系管理员授权", code="account_not_granted")
    if ref.status != JobStatus.SUCCEEDED:
        raise NotPublished("这条任务还没有发出，不能记录平台数据")


def job_metrics(session: Session, ctx: WorkspaceContext, job_id: uuid.UUID) -> JobMetrics:
    ref = _ref(session, ctx, job_id)
    rows = list(
        session.scalars(
            select(PostMetric)
            .where(PostMetric.workspace_id == ctx.workspace_id, PostMetric.job_id == job_id)
            .order_by(PostMetric.observed_at.desc(), PostMetric.created_at.desc(), PostMetric.id.desc())
            .limit(HISTORY)
        )
    )
    names = identity.display_names(session, [r.actor_id for r in rows])
    points = latest(session, ctx.workspace_id, [job_id]).get(job_id, {})
    pull = session.get(MetricPull, job_id)
    known = {m.value for m in Metric}
    can_edit = _can_edit(session, ctx, ref) and ref.status == JobStatus.SUCCEEDED
    readable = reads(ref.platform)
    return JobMetrics(
        job_id=ref.job_id,
        platform=ref.platform,
        post_id=ref.post_id,
        latest=[points[m] for m in Metric if m in points],
        history=[
            MetricRecord(
                metric=Metric(r.metric),
                value=r.value,
                source=Source(r.source),
                observed_at=_aware(r.observed_at),
                actor_name=names.get(r.actor_id) if r.actor_id else None,
                created_at=_aware(r.created_at),
            )
            for r in rows
            if r.metric in known
        ],
        reads=readable,
        can_refresh=can_edit and bool(readable) and ref.post_id is not None,
        next_pull_at=_aware(pull.next_at) if pull and pull.next_at else None,
        last_pull_at=_aware(pull.last_at) if pull and pull.last_at else None,
        last_error=pull.last_error if pull else None,
        can_edit=can_edit,
    )


# ---------------------------------------------------------------- writing


def _append(
    session: Session,
    ref: PostRef,
    values: dict[Metric, int],
    source: Source,
    actor_id: uuid.UUID | None,
    observed_at: datetime,
    *,
    dry_run: bool = False,
) -> tuple[int, int]:
    """Append values; returns ``(written, unchanged)``. An imported value is left out when the same
    value at the same time was imported before, or when it equals the post's latest imported value:
    importing the same table twice writes nothing the second time."""
    observed_at = _aware(observed_at)
    seen: set[tuple[str, datetime, int]] = set()
    newest: dict[str, PostMetric] = {}
    if source == Source.IMPORT:
        previous = session.scalars(
            select(PostMetric)
            .where(PostMetric.job_id == ref.job_id, PostMetric.source == Source.IMPORT.value)
            .order_by(PostMetric.observed_at, PostMetric.created_at, PostMetric.id)
        )
        for row in previous:
            seen.add((row.metric, _aware(row.observed_at), row.value))
            newest[row.metric] = row
    written = unchanged = 0
    for metric, value in values.items():
        last = newest.get(metric.value)
        if source == Source.IMPORT and (
            (metric.value, observed_at, value) in seen or (last is not None and last.value == value)
        ):
            unchanged += 1
            continue
        written += 1
        if not dry_run:
            session.add(
                PostMetric(
                    workspace_id=ref.workspace_id,
                    job_id=ref.job_id,
                    platform=ref.platform,
                    post_id=ref.post_id,
                    metric=metric.value,
                    value=value,
                    observed_at=observed_at,
                    source=source.value,
                    actor_id=actor_id,
                )
            )
    if written and not dry_run:
        session.flush()
    return written, unchanged


def _when(value: datetime | None, now: datetime) -> datetime:
    if value is None:
        return now
    if value.tzinfo is None:
        raise InvalidInput("时间要带时区")
    if value > now + FUTURE_SLACK:
        raise InvalidInput("数据时间不能晚于现在")
    return value


def enter(session: Session, ctx: WorkspaceContext, job_id: uuid.UUID, data: ManualIn) -> JobMetrics:
    """Values a member read on the platform and typed in."""
    ref = _ref(session, ctx, job_id)
    _editable(session, ctx, ref)
    values = data.values.present()
    if not values:
        raise InvalidInput("至少填写一项数据")
    _append(session, ref, values, Source.MANUAL, ctx.user.id, _when(data.observed_at, utcnow()))
    audit.record(
        session,
        ctx,
        "publish.metrics_entered",
        target_type="job",
        target_id=ref.job_id,
        target_label=ref.title,
        account_id=ref.account_id,
        details={"platform": ref.platform, "account": ref.account_name}
        | {m.value: v for m, v in values.items()},
    )
    return job_metrics(session, ctx, job_id)


# ---------------------------------------------------------------- import


KEEP_PARAMS = {"v", "id", "p", "vid", "item_id", "note_id", "aweme_id", "modal_id", "photoid"}
"""Query parameters that identify a post; every other one (tracking, sharing) is dropped."""
ID_LIKE = re.compile(r"(?=.*\d)[A-Za-z0-9_\-]{6,}")


def _url(raw: str) -> Any:
    text = raw.strip()
    if "://" not in text:
        text = f"https://{text}"
    return urlsplit(text)


def link_key(raw: str) -> str:
    """A post link without what varies between copies of it: scheme, ``www.``/``m.``, a trailing
    slash, the fragment and tracking parameters. YouTube's short and Shorts links become ``watch``."""
    parts = _url(raw)
    host = (parts.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    path = parts.path.rstrip("/")
    params = sorted((k.lower(), v) for k, v in parse_qsl(parts.query) if k.lower() in KEEP_PARAMS)
    if host == "youtu.be" and path:
        host, path, params = "youtube.com", "/watch", [("v", path.lstrip("/"))]
    elif host == "youtube.com" and path.startswith("/shorts/"):
        host, path, params = "youtube.com", "/watch", [("v", path.removeprefix("/shorts/"))]
    query = "&".join(f"{k}={v}" for k, v in params)
    return f"{host}{path}?{query}" if query else f"{host}{path}"


def _segments(raw: str) -> set[str]:
    """Parts of a link that look like a post ID (at least six characters, with a digit)."""
    parts = _url(raw)
    pieces = [p for p in parts.path.split("/") if p] + [v for _, v in parse_qsl(parts.query)]
    return {p for p in pieces if ID_LIKE.fullmatch(p)}


def _norm(text: str | None) -> str:
    return " ".join((text or "").split()).lower()


class _Posts:
    """The workspace's published jobs, indexed the ways an imported row can point at one."""

    def __init__(self, posts: list[PostRef]) -> None:
        self.by_job = {p.job_id: p for p in posts}
        self.by_post_id: dict[str, list[PostRef]] = defaultdict(list)
        self.by_link: dict[str, list[PostRef]] = defaultdict(list)
        self.by_segment: dict[str, list[PostRef]] = defaultdict(list)
        self.by_title: dict[str, list[PostRef]] = defaultdict(list)
        for post in posts:
            if post.post_id:
                self.by_post_id[post.post_id].append(post)
            for url in {u for u in (post.post_url, post.receipt_url) if u}:
                self.by_link[link_key(url)].append(post)
                for segment in _segments(url):
                    self.by_segment[segment].append(post)
            for title in {_norm(post.title), _norm(post.work_title)} - {""}:
                self.by_title[title].append(post)

    def match(self, row: ImportRow) -> list[PostRef]:
        found: dict[uuid.UUID, PostRef] = {}
        if row.post_id and row.post_id.strip():
            pid = row.post_id.strip()
            for post in self.by_post_id.get(pid, []) + self.by_segment.get(pid, []):
                found[post.job_id] = post
        if row.link and row.link.strip():
            for post in self.by_link.get(link_key(row.link), []):
                found[post.job_id] = post
            for segment in _segments(row.link):
                for post in self.by_post_id.get(segment, []):
                    found[post.job_id] = post
        return [p for p in found.values() if not row.platform or p.platform == row.platform]

    def suggest(self, row: ImportRow) -> list[PostRef]:
        """Jobs with the row's title (on its platform and account, when given): candidates only."""
        title = _norm(row.title)
        if not title:
            return []
        account = _norm(row.account)
        seen: dict[uuid.UUID, PostRef] = {}
        for post in self.by_title.get(title, []):
            if row.platform and post.platform != row.platform:
                continue
            if account and _norm(post.account_name) != account:
                continue
            seen[post.job_id] = post
        return list(seen.values())

    def identifies(
        self, job_id: uuid.UUID, *, post_id: str | None, link: str | None
    ) -> tuple[str | None, str | None]:
        """What of a confirmed row is worth keeping on the job: an ID or link no other job has."""
        keep_id = keep_link = None
        if post_id and post_id.strip():
            others = {p.job_id for p in self.by_post_id.get(post_id.strip(), [])} - {job_id}
            keep_id = post_id.strip() if not others else None
        if link and link.strip():
            others = {p.job_id for p in self.by_link.get(link_key(link), [])} - {job_id}
            keep_link = link.strip() if not others else None
        return keep_id, keep_link


def import_rows(session: Session, ctx: WorkspaceContext, data: ImportIn) -> ImportResult:
    """Attach a table of platform numbers to publish jobs. Each row is matched by the job a member
    chose, or by the post's ID or link; only a single match is written. ``dry_run`` only reports."""
    posts = _Posts(publishing.published_posts(session, ctx))
    allowed = accounts.granted_ids(session, ctx)
    now = utcnow()

    def usable(post: PostRef) -> bool:
        return allowed is None or (post.account_id is not None and post.account_id in allowed)

    def brief(post: PostRef) -> PostBrief:
        return PostBrief(
            job_id=post.job_id,
            platform=post.platform,
            account_id=post.account_id,
            account_name=post.account_name,
            work_id=post.work_id,
            title=post.title,
            finished_at=post.finished_at,
            receipt_url=post.receipt_url,
            post_id=post.post_id,
            can_act=usable(post),
        )

    def result(row: ImportRow, status: RowStatus, message: str, **kwargs: Any) -> ImportRowResult:
        return ImportRowResult(
            line=row.line,
            status=status,
            message=message,
            matched_by=kwargs.get("matched_by"),
            job=kwargs.get("job"),
            candidates=kwargs.get("candidates", []),
            written=kwargs.get("written", 0),
            unchanged=kwargs.get("unchanged", 0),
        )

    rows: list[ImportRowResult] = []
    for row in data.rows:
        values = row.values.present()
        if row.platform and not platforms.is_known(row.platform):
            rows.append(result(row, RowStatus.INVALID, f"不认识的平台「{row.platform}」"))
            continue
        if not values:
            rows.append(result(row, RowStatus.INVALID, "这一行没有数据"))
            continue
        if row.observed_at is not None and row.observed_at.tzinfo is None:
            rows.append(result(row, RowStatus.INVALID, "数据时间要带时区"))
            continue
        if row.observed_at is not None and row.observed_at > now + FUTURE_SLACK:
            rows.append(result(row, RowStatus.INVALID, "数据时间晚于现在"))
            continue

        post: PostRef | None
        how: str
        if row.job_id is not None:
            post, how = posts.by_job.get(row.job_id), "job"
            if post is None:
                ref = publishing.post_refs(session, ctx, [row.job_id]).get(row.job_id)
                message = "这条任务还没有发出" if ref else "找不到这条发布任务"
                rows.append(result(row, RowStatus.INVALID if ref else RowStatus.UNMATCHED, message))
                continue
        else:
            matches = posts.match(row)
            if len(matches) > 1:
                rows.append(
                    result(
                        row,
                        RowStatus.AMBIGUOUS,
                        f"对应 {len(matches)} 条发布任务，请选择是哪一条",
                        matched_by="post_id" if row.post_id else "link",
                        candidates=[brief(p) for p in matches[:CANDIDATES]],
                    )
                )
                continue
            if not matches:
                suggested = posts.suggest(row)
                if suggested:
                    rows.append(
                        result(
                            row,
                            RowStatus.AMBIGUOUS,
                            f"按标题找到 {len(suggested)} 条可能的发布任务，请确认是哪一条",
                            matched_by="title",
                            candidates=[brief(p) for p in suggested[:CANDIDATES]],
                        )
                    )
                else:
                    rows.append(
                        result(row, RowStatus.UNMATCHED, "没有找到对应的发布任务：请检查链接或帖子 ID")
                    )
                continue
            post, how = matches[0], ("post_id" if row.post_id and row.post_id.strip() else "link")

        if not usable(post):
            rows.append(
                result(
                    row,
                    RowStatus.FORBIDDEN,
                    f"你没有使用账号「{post.account_name}」的权限",
                    matched_by=how,
                    job=brief(post),
                )
            )
            continue
        written, unchanged = _append(
            session,
            post,
            values,
            Source.IMPORT,
            ctx.user.id,
            row.observed_at or now,
            dry_run=data.dry_run,
        )
        if written and how == "job" and not data.dry_run:
            keep_id, keep_link = posts.identifies(post.job_id, post_id=row.post_id, link=row.link)
            publishing.remember_post(session, ctx, post.job_id, post_id=keep_id, post_url=keep_link)
        status = (
            RowStatus.UNCHANGED if not written else RowStatus.MATCHED if data.dry_run else RowStatus.WRITTEN
        )
        message = (
            "数据和上次导入的一样，不再写入"
            if not written
            else f"{'将写入' if data.dry_run else '已写入'} {written} 项"
            + (f"，{unchanged} 项没有变化" if unchanged else "")
        )
        rows.append(
            result(
                row, status, message, matched_by=how, job=brief(post), written=written, unchanged=unchanged
            )
        )

    counts = defaultdict(int)
    for r in rows:
        counts[r.status] += 1
    out = ImportResult(
        dry_run=data.dry_run,
        rows=rows,
        written=sum(r.written for r in rows),
        posts=counts[RowStatus.WRITTEN] + counts[RowStatus.MATCHED],
        unchanged=counts[RowStatus.UNCHANGED],
        ambiguous=counts[RowStatus.AMBIGUOUS],
        unmatched=counts[RowStatus.UNMATCHED],
        forbidden=counts[RowStatus.FORBIDDEN],
        invalid=counts[RowStatus.INVALID],
    )
    if out.written and not data.dry_run:
        audit.record(
            session,
            ctx,
            "publish.metrics_imported",
            target_type="workspace",
            target_label="导入平台数据",
            details={"rows": len(data.rows), "posts": out.posts, "values": out.written},
        )
    return out


# ---------------------------------------------------------------- official pulls


def stage_at(published_at: datetime, now: datetime) -> int:
    """How many checkpoints have come by ``now``."""
    return sum(1 for c in CHECKPOINTS if _aware(published_at) + c <= now)


def track(session: Session, job_id: uuid.UUID) -> bool:
    """Schedule official pulls for a job that was just published with a post ID, on a platform
    whose metrics are connected. Returns whether a schedule was added."""
    if session.get(MetricPull, job_id) is not None:
        return False
    ref = publishing.post_ref(session, job_id)
    if ref is None or not ref.post_id or ref.status != JobStatus.SUCCEEDED or not reads(ref.platform):
        return False
    published = _aware(ref.finished_at or utcnow())
    session.add(
        MetricPull(
            job_id=ref.job_id,
            workspace_id=ref.workspace_id,
            account_id=ref.account_id,
            platform=ref.platform,
            post_id=ref.post_id,
            published_at=published,
            stage=0,
            next_at=published + CHECKPOINTS[0],
        )
    )
    session.flush()
    return True


def _task(row: MetricPull) -> PullTask:
    return PullTask(
        job_id=row.job_id,
        workspace_id=row.workspace_id,
        account_id=row.account_id,
        platform=row.platform,
        post_id=row.post_id,
        published_at=_aware(row.published_at),
    )


def claim_pulls(session: Session, now: datetime, limit: int = 50) -> list[PullTask]:
    """Pulls that are due. Each is pushed back by ``LEASE`` first, so another server process does
    not take it too; finishing it (``pull_done``) sets the real next time."""
    rows = list(
        session.scalars(
            select(MetricPull)
            .where(MetricPull.next_at.is_not(None), MetricPull.next_at <= now)
            .order_by(MetricPull.next_at)
            .limit(limit)
        )
    )
    tasks = []
    for row in rows:
        claimed = session.execute(
            update(MetricPull)
            .where(MetricPull.job_id == row.job_id, MetricPull.next_at == row.next_at)
            .values(next_at=now + LEASE)
            .execution_options(synchronize_session=False)
        )
        if claimed.rowcount == 1:  # type: ignore[attr-defined]
            tasks.append(_task(row))
    return tasks


def _official_values(counts: official.Counts) -> dict[Metric, int]:
    known = {m.value for m in Metric}
    return {Metric(k): v for k, v in counts.items() if k in known and v is not None}


def pull_done(
    session: Session,
    task: PullTask,
    counts: official.Counts | None,
    *,
    now: datetime,
    error: str | None = None,
    retry: bool = False,
) -> int:
    """Record a scheduled pull: the values the platform gave (``None`` when it gave nothing) and
    when to ask next. ``retry``: the platform could not be reached; ask again soon. Returns how
    many values were written."""
    row = session.get(MetricPull, task.job_id)
    ref = publishing.post_ref(session, task.job_id)
    if row is None or ref is None:
        return 0
    written = 0
    if counts is not None:
        written, _ = _append(session, ref, _official_values(counts), Source.OFFICIAL, None, now)
    row.last_at = now
    row.last_error = error[:300] if error else None
    published = _aware(row.published_at)
    if retry and now + RETRY < published + GIVE_UP:
        row.next_at = now + RETRY
    else:
        row.stage = max(row.stage, stage_at(published, now))
        row.next_at = published + CHECKPOINTS[row.stage] if row.stage < len(CHECKPOINTS) else None
    return written


def refresh_target(session: Session, ctx: WorkspaceContext, job_id: uuid.UUID) -> PullTask:
    """The pull behind 「从平台更新」: checks the member, the platform and how recently it ran."""
    ref = _ref(session, ctx, job_id)
    _editable(session, ctx, ref)
    if not reads(ref.platform):
        raise MetricsNotConnected("这个平台的数据还没有接入：可以从平台导出表格导入，或者手填")
    if not ref.post_id:
        raise MetricsNotConnected("这条发布没有记下平台上的帖子 ID，读不到数据：可以导入或手填")
    track(session, job_id)
    pull = session.get(MetricPull, job_id)
    if pull is not None and pull.last_at is not None and utcnow() - _aware(pull.last_at) < REFRESH_GAP:
        raise Conflict("刚刚从平台更新过，5 分钟后再试", code="metrics_refreshed_recently")
    if pull is None:  # pragma: no cover - track() just made sure there is one
        raise MetricsNotConnected("这条发布读不到平台数据")
    return _task(pull)


def refreshed(session: Session, ctx: WorkspaceContext, task: PullTask, counts: official.Counts) -> JobMetrics:
    """Record what 「从平台更新」 read. The schedule stays as it was."""
    now = utcnow()
    ref = _ref(session, ctx, task.job_id)
    _append(session, ref, _official_values(counts), Source.OFFICIAL, None, now)
    pull = session.get(MetricPull, task.job_id)
    if pull is not None:
        pull.last_at = now
        pull.last_error = None
    return job_metrics(session, ctx, task.job_id)
