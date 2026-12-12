"""What the agent (and MCP clients) can do in ThingPrism: one function per tool, each going through
the same service calls as the pages, with the member's role, grants and audit log.

Tools are grouped by risk. ``read`` changes nothing. ``write`` changes something inside ThingPrism;
text never replaces a document directly — it becomes a suggestion the member accepts in the editor.
``publish`` acts on a platform; in an agent task it always waits for a member.

Nothing here reaches a platform any other way than the publishing queue and the login check the
pages use: no scraping, no automation of platform pages beyond what a member could start by hand.
"""

import json
import statistics
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict
from thingprism.integrations.llm.tools import ToolSpec
from thingprism.integrations.web import Outbound
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import AccountUpdate, SessionKind
from thingprism.modules.ai import service as ai
from thingprism.modules.content import service as content
from thingprism.modules.content.schemas import VariantCreate, WorkCreate
from thingprism.modules.insights import service as insights
from thingprism.modules.metrics import service as metrics
from thingprism.modules.metrics.schemas import METRIC_LABELS, SOURCE_LABELS, Metric, MetricPoint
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
from thingprism.modules.research import service as research
from thingprism.modules.research.schemas import NoteCreate
from thingprism.modules.workspace.schemas import FEATURE_LABELS, ROLE_LABELS, ROLE_RANK, Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext

from .schemas import Risk

MAX_TEXT = 6_000
"""Longest text a tool hands back (a work's body, a source); the rest is cut."""
MAX_PUBLISH_TARGETS = 20
"""Accounts one agent task may publish to, over all its calls."""


@dataclass
class Budget:
    """What an agent task has used so far (``None`` outside a task)."""

    published: int = 0


@dataclass
class ToolContext:
    session: Session
    ctx: WorkspaceContext
    box: SecretBox
    outbound: Outbound
    embedded: bool
    """This server runs the built-in runner (personal mode)."""
    timezone: str = "Asia/Shanghai"
    key: str = ""
    """Unique per call; makes publishing idempotent."""
    budget: Budget | None = None
    origin: str = "AI 任务"
    """Who wrote suggestions, as shown in the editor."""

    @property
    def ws(self) -> uuid.UUID:
        return self.ctx.workspace_id

    def link(self, path: str) -> str:
        return f"/w/{self.ws}/{path.lstrip('/')}"


class InvalidInput(AppError):
    status = 422
    code = "tool_arguments_invalid"


class Args(BaseModel):
    model_config = ConfigDict(extra="ignore")


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    description: str
    risk: Risk
    min_role: Role
    args: type[Args]
    run: Callable[[ToolContext, Any], dict[str, Any]]
    summarize: Callable[[ToolContext, Any], str] | None = None
    limit: int = 8_000
    """Longest result text the model gets back from one call."""
    feature: Feature | None = None
    """The workspace feature whose data it reads or changes; None for what every workspace has."""

    def schema(self) -> dict[str, Any]:
        return _clean(self.args.model_json_schema())

    def spec(self) -> ToolSpec:
        return ToolSpec(name=self.name, description=self.description, parameters=self.schema())

    def allowed(self, ctx: WorkspaceContext) -> bool:
        return self.refusal(ctx) is None

    def refusal(self, ctx: WorkspaceContext) -> str | None:
        """Why ``ctx`` may not use the tool, or None."""
        if self.feature is not None and self.feature not in ctx.features:
            return f"这个工作区没有开通「{FEATURE_LABELS[self.feature]}」"
        if ROLE_RANK[ctx.role] < ROLE_RANK[self.min_role]:
            return f"「{self.title}」需要{ROLE_LABELS[self.min_role]}及以上角色"
        return None


def _clean(schema: Any) -> Any:
    """Drop pydantic's ``title`` keywords (not properties named title): shorter prompts, same meaning."""
    if isinstance(schema, dict):
        return {k: _clean(v) for k, v in schema.items() if not (k == "title" and isinstance(v, str))}
    if isinstance(schema, list):
        return [_clean(v) for v in schema]
    return schema


def parse(tool: Tool, raw: dict[str, Any] | None) -> Any:
    """Validate the model's arguments; raises ``InvalidInput`` with a message the model can act on."""
    if raw is None:
        raise InvalidInput("参数不是有效的 JSON 对象", code="tool_arguments_invalid")
    try:
        return tool.args.model_validate(raw)
    except ValidationError as exc:
        problems = "；".join(
            f"{'.'.join(str(p) for p in error['loc']) or '参数'}：{error['msg']}"
            for error in exc.errors()[:5]
        )
        raise InvalidInput(f"参数有误：{problems}", code="tool_arguments_invalid") from None


def as_text(output: dict[str, Any], limit: int = 8_000) -> str:
    text = json.dumps(output, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit] + "…（已截断）"


def _cut(text: str, limit: int = MAX_TEXT) -> str:
    return text if len(text) <= limit else text[:limit] + "…（后面还有，已截断）"


def _when(value: datetime | None) -> str | None:
    return value.isoformat(timespec="minutes") if value else None


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def parse_time(t: ToolContext, value: str) -> datetime | None:
    """An ISO 8601 time from the model; without an offset it is read in the task's time zone."""
    if not value.strip():
        return None
    try:
        at = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise InvalidInput(
            "时间格式不对，请用 ISO 8601，例如 2026-12-10T10:00:00+08:00", code="bad_time"
        ) from None
    if at.tzinfo is None:
        at = at.replace(tzinfo=_zone(t.timezone))
    if at < utcnow() - timedelta(minutes=1):
        raise InvalidInput("时间已经过去了，请换一个将来的时间", code="time_in_past")
    return at


# ---------------------------------------------------------------- read


class NoArgs(Args):
    pass


def _overview(t: ToolContext, _: NoArgs) -> dict[str, Any]:
    s, ctx = t.session, t.ctx
    works = content.list_works(s, ctx, limit=1).total
    attention = content.list_variants(s, ctx, attention=True, limit=1).total
    accounts_list = accounts.list_accounts(s, ctx)
    by_status: dict[str, int] = {}
    for a in accounts_list:
        by_status[a.status_label] = by_status.get(a.status_label, 0) + 1
    summary = publishing.summary(s, ctx)
    runners = (
        accounts.list_runners(s, ctx, embedded=t.embedded)
        if ROLE_RANK[ctx.role] >= ROLE_RANK[Role.OPERATOR]
        else []
    )
    now = utcnow().astimezone(_zone(t.timezone))
    return {
        "now": now.isoformat(timespec="minutes"),
        "works": works,
        "variants_needing_attention": attention,
        "accounts": {
            "total": len(accounts_list),
            "by_status": by_status,
            "paused": sum(a.paused for a in accounts_list),
        },
        "publishing": {
            **summary.counts.model_dump(),
            "needs_attention": summary.attention,
            "succeeded_today": summary.today_succeeded,
            "next_scheduled_at": _when(summary.next_scheduled_at),
        },
        "runners": [
            {"name": r.name, "online": r.online, "last_seen_at": _when(r.last_seen_at)} for r in runners
        ],
        "links": {"workbench": t.link(""), "publish": t.link("publish"), "accounts": t.link("accounts")},
    }


class ListWorks(Args):
    query: str = Field(default="", max_length=100, description="按标题或摘要搜索；留空列出最近修改的")
    limit: int = Field(default=20, ge=1, le=50)


def _list_works(t: ToolContext, a: ListWorks) -> dict[str, Any]:
    page = content.list_works(t.session, t.ctx, q=a.query or None, limit=a.limit)
    return {
        "total": page.total,
        "works": [
            {
                "id": w.id,
                "title": w.title or "（无标题）",
                "summary": w.summary,
                "updated_at": _when(w.updated_at),
                "link": t.link(f"works/{w.id}/edit"),
            }
            for w in page.items
        ],
    }


class WorkRef(Args):
    work_id: uuid.UUID


def _get_work(t: ToolContext, a: WorkRef) -> dict[str, Any]:
    work = content.get_work(t.session, t.ctx, a.work_id)
    draft = content.get_draft(t.session, t.ctx, work.master_document_id)
    return {
        "id": work.id,
        "title": work.title or "（无标题）",
        "master_document_id": work.master_document_id,
        "text": _cut(content.plain_text(draft.body)),
        "variants": [
            {"variant_id": d.id, "platform": d.platform, "title": d.title, "format": d.format}
            for d in work.documents
            if d.platform
        ],
        "link": t.link(f"works/{work.id}/edit"),
    }


class ListVariants(Args):
    platform: str = Field(default="", description="平台 ID，例如 xiaohongshu；留空表示全部")
    needs_attention: bool = Field(default=False, description="只看有错误或母稿已更新的平台稿")
    query: str = Field(default="", max_length=100)
    limit: int = Field(default=20, ge=1, le=50)


def _list_variants(t: ToolContext, a: ListVariants) -> dict[str, Any]:
    page = content.list_variants(
        t.session,
        t.ctx,
        platform=a.platform or None,
        attention=a.needs_attention,
        q=a.query or None,
        limit=a.limit,
    )
    return {
        "total": page.total,
        "variants": [
            {
                "variant_id": v.document_id,
                "work_id": v.work_id,
                "work_title": v.work_title,
                "platform": v.platform,
                "format": v.format,
                "title": v.title,
                "errors": v.errors,
                "warnings": v.warnings,
                "master_changed": v.behind,
                "link": t.link(f"works/{v.work_id}/variants/{v.document_id}"),
            }
            for v in page.items
        ],
    }


class VariantRef(Args):
    variant_id: uuid.UUID


def _get_variant(t: ToolContext, a: VariantRef) -> dict[str, Any]:
    v = content.variant_review(t.session, t.ctx, a.variant_id)
    return {
        **v.model_dump(mode="json", exclude={"text", "issues"}),
        "text": _cut(v.text),
        "issues": [{"level": i.level, "field": i.field, "message": i.message} for i in v.issues],
        "link": t.link(f"works/{v.work_id}/variants/{v.document_id}"),
    }


def _list_platforms(t: ToolContext, _: NoArgs) -> dict[str, Any]:
    return {
        "platforms": [
            {
                "id": p.id,
                "name": p.name,
                "formats": [{"kind": f.kind, "label": f.label} for f in p.formats],
                "title_max": p.title_max,
                "text_max": p.text_max,
                "tags_max": p.tags_max,
            }
            for p in platforms.list_platforms()
        ]
    }


class ListAccounts(Args):
    platform: str = Field(default="", description="平台 ID；留空表示全部")
    status: str = Field(
        default="", description="active、logged_out、needs_verification 或 disabled；留空表示全部"
    )
    tag: str = Field(default="", max_length=40)


def _list_accounts(t: ToolContext, a: ListAccounts) -> dict[str, Any]:
    rows = accounts.list_accounts(t.session, t.ctx, platform=a.platform or None)
    rows = [r for r in rows if (not a.status or r.status == a.status) and (not a.tag or a.tag in r.tags)]
    return {
        "total": len(rows),
        "accounts": [
            {
                "id": r.id,
                "platform": r.platform,
                "name": r.name,
                "status": r.status,
                "status_label": r.status_label,
                "reason": r.status_reason,
                "paused": r.paused,
                "tags": r.tags,
                "owner": r.owner_name,
                "last_checked_at": _when(r.last_checked_at),
                "checking": r.checking,
                "can_use": r.can_use,
                "link": t.link(f"accounts?account={r.id}"),
            }
            for r in rows[:100]
        ],
    }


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
        "scheduled_at": _when(j.scheduled_at),
        "finished_at": _when(j.finished_at),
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
                "started_at": _when(at.started_at),
                "ended_at": _when(at.ended_at),
            }
            for at in job.attempts_detail
        ],
    }


def _list_runners(t: ToolContext, _: NoArgs) -> dict[str, Any]:
    runners = accounts.list_runners(t.session, t.ctx, embedded=t.embedded)
    return {
        "runners": [
            {
                "name": r.name,
                "kind": r.kind,
                "online": r.online,
                "last_seen_at": _when(r.last_seen_at),
                "browser_profiles": r.environments,
            }
            for r in runners
        ],
        "link": t.link("runners"),
    }


class InsightsArgs(Args):
    days: int = Field(default=7, ge=1, le=90, description="最近几天，含今天")
    platform: str = Field(default="")


def _insights(t: ToolContext, a: InsightsArgs) -> dict[str, Any]:
    offset = utcnow().astimezone(_zone(t.timezone)).utcoffset() or timedelta()
    out = insights.overview(
        t.session,
        t.ctx,
        days=a.days,
        platform=a.platform or None,
        tz_offset=int(offset.total_seconds() // 60),
    )
    return {"insights": out.model_dump(mode="json"), "link": t.link("insights")}


class MetricsArgs(Args):
    days: int = Field(default=7, ge=1, le=90, description="最近几天发出的帖子，含今天")
    platform: str = Field(default="", description="只看一个平台（平台 ID）；留空表示全部")
    account_id: uuid.UUID | None = None
    work_id: uuid.UUID | None = None


SLOTS = ((0, 6, "凌晨 0–6 点"), (6, 11, "上午 6–11 点"), (11, 14, "中午 11–14 点"), (14, 18, "下午 14–18 点"))
LATE = "晚上 18–24 点"
POSTS_SHOWN = 20
GROUPS_SHOWN = 15


def _slot(hour: int) -> str:
    return next((label for start, end, label in SLOTS if start <= hour < end), LATE)


def _median(values: list[int]) -> float | int:
    middle = statistics.median(values)
    return int(middle) if float(middle).is_integer() else round(middle, 1)


def _metric_stats(points: list[dict[Metric, MetricPoint]]) -> dict[str, str]:
    """Per metric: how many posts have a value (n), their total and median; "未接入" when none."""
    out: dict[str, str] = {}
    for metric in Metric:
        values = [p[metric].value for p in points if metric in p]
        out[metric.value] = (
            f"n={len(values)}，合计 {sum(values)}，中位数 {_median(values)}" if values else "未接入"
        )
    return out


def _post_metrics(t: ToolContext, a: MetricsArgs) -> dict[str, Any]:
    zone = _zone(t.timezone)
    now = utcnow()
    first_day = now.astimezone(zone).date() - timedelta(days=a.days - 1)
    since = datetime.combine(first_day, time.min, tzinfo=zone)
    jobs, _ = publishing.facts(
        t.session, t.ctx, since=since, until=now, platform=a.platform or None, account_id=a.account_id
    )
    published = [
        j for j in jobs if j.status == JobStatus.SUCCEEDED and (a.work_id is None or j.work_id == a.work_id)
    ]
    points = metrics.latest(t.session, t.ws, [j.id for j in published])

    def local(job: Any) -> datetime:
        return (job.finished_at or job.created_at).astimezone(zone)

    def name(platform: str) -> str:
        return platforms.platform_name(platform)

    def groups(key: Callable[[Any], str]) -> list[dict[str, Any]]:
        grouped: dict[str, list[Any]] = defaultdict(list)
        for job in published:
            grouped[key(job)].append(job)
        rows = [
            {
                "group": label,
                "posts": len(group),
                "posts_with_data": sum(1 for j in group if points.get(j.id)),
                "metrics": _metric_stats([points.get(j.id, {}) for j in group]),
            }
            for label, group in grouped.items()
        ]
        return sorted(rows, key=lambda r: -r["posts"])[:GROUPS_SHOWN]

    def value(point: MetricPoint) -> str:
        seen = point.observed_at.astimezone(zone)
        return f"{point.value}（{SOURCE_LABELS[point.source]} · {seen:%m-%d %H:%M}）"

    sources: Counter[str] = Counter()
    for found in points.values():
        for point in found.values():
            sources[SOURCE_LABELS[point.source]] += 1
    return {
        "period": {"since": _when(since), "until": _when(now), "timezone": t.timezone},
        "metrics": {m.value: METRIC_LABELS[m] for m in Metric},
        "published_posts": len(published),
        "posts_with_data": sum(1 for j in published if points.get(j.id)),
        "values_by_source": dict(sources),
        "note": (
            "每条帖子取每项指标最近一次的值，括号里是来源和观测时间。各帖子的观测时间不同，发布越久数值通常越大，"
            "比较时要考虑。n 是有这项数据的帖子数；没有数据的帖子不计入合计和中位数，也不当作 0。"
            "样本量小时差异可能只是偶然，不能说明因果。"
        ),
        "by_variant": groups(lambda j: f"{j.work_title or '未命名作品'} · {name(j.platform)}"),
        "by_account": groups(lambda j: f"{name(j.platform)} · {j.account_name}"),
        "by_time_slot": groups(lambda j: _slot(local(j).hour)),
        "posts": [
            {
                "work_title": j.work_title,
                "platform": name(j.platform),
                "account": j.account_name,
                "published_at": _when(local(j)),
                "time_slot": _slot(local(j).hour),
                "metrics": {p.metric.value: value(p) for p in points.get(j.id, {}).values()} or "未接入",
                "link": t.link(f"publish?job={j.id}"),
            }
            for j in published[:POSTS_SHOWN]
        ],
        "posts_shown": min(len(published), POSTS_SHOWN),
        "link": t.link("insights"),
    }


class ListSources(Args):
    query: str = Field(default="", max_length=100)
    limit: int = Field(default=20, ge=1, le=50)


def _list_sources(t: ToolContext, a: ListSources) -> dict[str, Any]:
    page = research.list_sources(t.session, t.ctx, q=a.query or None, limit=a.limit)
    return {
        "total": page.total,
        "sources": [
            {"id": s.id, "kind": s.kind, "title": s.title, "url": s.url, "preview": s.preview[:200]}
            for s in page.items
        ],
    }


class SourceRef(Args):
    source_id: uuid.UUID


def _read_source(t: ToolContext, a: SourceRef) -> dict[str, Any]:
    src = research.get_source(t.session, t.ctx, a.source_id)
    return {
        "id": src.id,
        "title": src.title,
        "url": src.url,
        "text": _cut(src.content),
        "link": t.link("sources"),
    }


class SearchArgs(Args):
    query: str = Field(min_length=1, max_length=200)


def _web_search(t: ToolContext, a: SearchArgs) -> dict[str, Any]:
    out = research.search(t.session, t.ctx, a.query, t.box, t.outbound)
    return {"results": [r.model_dump(include={"title", "url", "snippet"}) for r in out.results[:10]]}


# ---------------------------------------------------------------- write


class CreateWork(Args):
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(
        default="",
        max_length=50_000,
        description="正文（可用简单 Markdown）。会作为建议放进作品，成员在编辑器里确认后才写入",
    )


def _create_work(t: ToolContext, a: CreateWork) -> dict[str, Any]:
    work = content.create_work(t.session, t.ctx, WorkCreate(title=a.title))
    out: dict[str, Any] = {
        "work_id": work.id,
        "master_document_id": work.master_document_id,
        "link": t.link(f"works/{work.id}/edit"),
    }
    if a.text.strip():
        ai.propose(
            t.session,
            t.ctx,
            work.master_document_id,
            instruction=f"初稿：{a.title}",
            text=a.text,
            author=t.origin,
        )
        out["text"] = "正文已作为建议放进作品，等成员在编辑器里采纳"
    return out


class CreateVariants(Args):
    work_id: uuid.UUID
    platforms: list[str] = Field(
        min_length=1, max_length=20, description="平台 ID 列表，可用 list_platforms 查看"
    )


def _create_variants(t: ToolContext, a: CreateVariants) -> dict[str, Any]:
    work = content.create_variants(t.session, t.ctx, a.work_id, VariantCreate(platforms=a.platforms))
    return {
        "variants": [
            {
                "variant_id": d.id,
                "platform": d.platform,
                "title": d.title,
                "link": t.link(f"works/{work.id}/variants/{d.id}"),
            }
            for d in work.documents
            if d.platform
        ]
    }


class ProposeText(Args):
    document_id: uuid.UUID = Field(description="作品的 master_document_id，或平台稿的 variant_id")
    text: str = Field(
        min_length=1, max_length=50_000, description="正文。母稿可用简单 Markdown；平台稿用纯文本"
    )
    title: str = Field(default="", max_length=200, description="平台稿的新标题（只对平台稿有效）")
    tags: list[str] = Field(
        default_factory=list, max_length=30, description="平台稿的话题，不带 #（只对平台稿有效）"
    )
    reason: str = Field(default="", max_length=200, description="为什么这样写，一句话")


def _propose_text(t: ToolContext, a: ProposeText) -> dict[str, Any]:
    proposal = ai.propose(
        t.session,
        t.ctx,
        a.document_id,
        instruction=a.reason or "AI 任务建议的修改",
        text=a.text,
        title=a.title or None,
        tags=a.tags,
        author=t.origin,
    )
    return {
        "suggestion_id": proposal.suggestion_id,
        "status": "已作为建议放进文稿，等成员在编辑器里采纳",
        "link": t.link(f"works/{proposal.work_id}/variants/{proposal.document_id}")
        if proposal.variant
        else t.link(f"works/{proposal.work_id}/edit"),
    }


class SaveNote(Args):
    title: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1, max_length=100_000)


def _save_note(t: ToolContext, a: SaveNote) -> dict[str, Any]:
    note = research.create_note(t.session, t.ctx, NoteCreate(title=a.title, text=a.text))
    return {"source_id": note.id, "link": t.link("sources")}


class AccountIds(Args):
    account_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)


def _each_account(t: ToolContext, ids: list[uuid.UUID], act: Callable[[uuid.UUID], None]) -> dict[str, Any]:
    names = accounts.account_names(t.session, ids)
    done: list[str] = []
    skipped: list[dict[str, str]] = []
    for account_id in dict.fromkeys(ids):
        label = "·".join(reversed(names.get(account_id, ("", str(account_id)))))
        try:
            with t.session.begin_nested():
                accounts.get_account(t.session, t.ctx, account_id)
                act(account_id)
        except AppError as exc:
            skipped.append({"account": label, "reason": exc.message})
            continue
        done.append(label)
    return {"done": done, "skipped": skipped}


def _check_logins(t: ToolContext, a: AccountIds) -> dict[str, Any]:
    def act(account_id: uuid.UUID) -> None:
        accounts.start_session(t.session, t.ctx, account_id, SessionKind.CHECK)

    out = _each_account(t, a.account_ids, act)
    out["note"] = "检查在执行节点后台进行，通常一两分钟后可以用 list_accounts 查看结果"
    return out


class PauseAccounts(Args):
    account_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    paused: bool = Field(description="true 暂停，false 恢复")
    reason: str = Field(default="", max_length=200)


def _pause_accounts(t: ToolContext, a: PauseAccounts) -> dict[str, Any]:
    def act(account_id: uuid.UUID) -> None:
        if a.paused:
            accounts.pause_account(t.session, t.ctx, account_id, a.reason or "AI 任务暂停")
        else:
            accounts.resume_account(t.session, t.ctx, account_id)

    return _each_account(t, a.account_ids, act)


class TagAccounts(Args):
    account_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
    add: list[str] = Field(default_factory=list, max_length=10)
    remove: list[str] = Field(default_factory=list, max_length=10)


def _tag_accounts(t: ToolContext, a: TagAccounts) -> dict[str, Any]:
    add = [x.strip() for x in a.add if x.strip()]
    remove = {x.strip() for x in a.remove if x.strip()}

    def act(account_id: uuid.UUID) -> None:
        current = accounts.get_account(t.session, t.ctx, account_id).tags
        new = [x for x in current if x not in remove]
        new += [x for x in dict.fromkeys(add) if x not in new]
        if new != current:
            accounts.update_account(t.session, t.ctx, account_id, AccountUpdate(tags=new))

    return _each_account(t, a.account_ids, act)


# ---------------------------------------------------------------- publish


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
    when = f"{at.astimezone(_zone(t.timezone)):%m-%d %H:%M} 开始" if at else "立即"
    gap = f"，每个间隔 {a.interval_minutes} 分钟" if a.interval_minutes and len(a.account_ids) > 1 else ""
    warnings = "".join(f"\n注意：{i.message}" for i in _confirmations(t, a))
    if a.mode == PublishMode.SEMI:
        return (
            f"把「{v.title or v.work_title}」（{platforms.platform_name(v.platform)}）填进 {who} 的发布页，"
            f"{when}{gap}，停在发布前等你点发布{warnings}"
        )
    name = platforms.platform_name(v.platform)
    return f"发布「{v.title or v.work_title}」（{name}）到 {who}，{when}{gap}{warnings}"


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


# ---------------------------------------------------------------- registry


TOOLS: dict[str, Tool] = {
    tool.name: tool
    for tool in [
        Tool(
            "workspace_overview",
            "工作区概况",
            "工作区现在的概况：作品数、需要处理的平台稿、账号状态、发布统计、执行节点，以及当前时间。开始一件事前先看这个。",
            Risk.READ,
            Role.VIEWER,
            NoArgs,
            _overview,
        ),
        Tool(
            "list_works",
            "列出作品",
            "列出或搜索作品（母稿）。",
            Risk.READ,
            Role.VIEWER,
            ListWorks,
            _list_works,
            feature=Feature.CONTENT,
        ),
        Tool(
            "get_work",
            "查看作品",
            "查看一篇作品：母稿正文和它的各平台稿。",
            Risk.READ,
            Role.VIEWER,
            WorkRef,
            _get_work,
            feature=Feature.CONTENT,
        ),
        Tool(
            "list_variants",
            "列出平台稿",
            "列出平台稿，可以只看有问题的（平台会拒绝的错误、母稿已更新）。",
            Risk.READ,
            Role.VIEWER,
            ListVariants,
            _list_variants,
            feature=Feature.CONTENT,
        ),
        Tool(
            "get_variant",
            "查看平台稿",
            "查看一份平台稿：标题、正文、话题、图片数，以及平台规则检查出的问题。",
            Risk.READ,
            Role.VIEWER,
            VariantRef,
            _get_variant,
            feature=Feature.CONTENT,
        ),
        Tool(
            "list_platforms",
            "平台规则",
            "支持的平台、内容形式和字数限制。",
            Risk.READ,
            Role.VIEWER,
            NoArgs,
            _list_platforms,
        ),
        Tool(
            "list_accounts",
            "列出账号",
            "列出平台账号和登录状态，可按平台、状态、标签筛选。",
            Risk.READ,
            Role.VIEWER,
            ListAccounts,
            _list_accounts,
            feature=Feature.ACCOUNTS,
        ),
        Tool(
            "list_publish_jobs",
            "列出发布任务",
            "列出发布任务，可按状态、作品、账号筛选，或只看需要处理的。",
            Risk.READ,
            Role.VIEWER,
            ListJobs,
            _list_jobs,
            feature=Feature.PUBLISHING,
        ),
        Tool(
            "get_publish_job",
            "查看发布任务",
            "查看一条发布任务的详情和每次尝试的结果、失败原因。",
            Risk.READ,
            Role.VIEWER,
            JobRef,
            _get_job,
            feature=Feature.PUBLISHING,
        ),
        Tool(
            "list_runners",
            "执行节点",
            "执行节点是否在线、最后联系时间。",
            Risk.READ,
            Role.OPERATOR,
            NoArgs,
            _list_runners,
            feature=Feature.ACCOUNTS,
        ),
        Tool(
            "publish_insights",
            "发布复盘",
            "最近几天的发布结果统计：按平台、账号、作品，失败原因和建议。",
            Risk.READ,
            Role.VIEWER,
            InsightsArgs,
            _insights,
            feature=Feature.PUBLISHING,
        ),
        Tool(
            "post_metrics",
            "平台数据",
            "最近几天发出的帖子在平台上的数据（阅读/播放、点赞、评论、分享、收藏）：每条帖子的最新值和来源"
            "（官方接口、导入、手填），以及按平台稿、平台、账号、发布时段分组的样本量、合计和中位数。没有数据的是「未接入」。",
            Risk.READ,
            Role.VIEWER,
            MetricsArgs,
            _post_metrics,
            limit=20_000,
            feature=Feature.PUBLISHING,
        ),
        Tool(
            "list_sources",
            "列出资料",
            "列出或搜索资料库里的网页、文件和笔记。",
            Risk.READ,
            Role.VIEWER,
            ListSources,
            _list_sources,
            feature=Feature.CONTENT,
        ),
        Tool(
            "read_source",
            "阅读资料",
            "读取一条资料的正文。",
            Risk.READ,
            Role.VIEWER,
            SourceRef,
            _read_source,
            feature=Feature.CONTENT,
        ),
        Tool(
            "web_search",
            "联网搜索",
            "用管理员配置的搜索服务搜索网页（只返回搜索结果，不打开平台页面）。",
            Risk.READ,
            Role.EDITOR,
            SearchArgs,
            _web_search,
            feature=Feature.CONTENT,
        ),
        Tool(
            "create_work",
            "新建作品",
            "新建一篇作品。给了正文时，正文作为建议放进去，成员在编辑器里采纳后才写入。",
            Risk.WRITE,
            Role.EDITOR,
            CreateWork,
            _create_work,
            feature=Feature.CONTENT,
        ),
        Tool(
            "create_variants",
            "生成平台稿",
            "从作品的母稿为指定平台生成平台稿；已有的平台会跳过。",
            Risk.WRITE,
            Role.EDITOR,
            CreateVariants,
            _create_variants,
            feature=Feature.CONTENT,
        ),
        Tool(
            "propose_text",
            "建议改写",
            "为母稿或平台稿写一版文字。不会直接改动文稿：它成为编辑器里的建议，成员看过差异后采纳。平台稿会替换标题、正文和话题，图片不变；母稿会在末尾加入。",
            Risk.WRITE,
            Role.EDITOR,
            ProposeText,
            _propose_text,
            feature=Feature.CONTENT,
        ),
        Tool(
            "save_note",
            "保存笔记",
            "把一段文字（例如报告、复盘）保存为资料库里的笔记。",
            Risk.WRITE,
            Role.EDITOR,
            SaveNote,
            _save_note,
            feature=Feature.CONTENT,
        ),
        Tool(
            "check_logins",
            "检查登录",
            "在执行节点后台打开平台，检查账号是否仍然登录。和账号页的「检查登录」相同。",
            Risk.WRITE,
            Role.OPERATOR,
            AccountIds,
            _check_logins,
            feature=Feature.ACCOUNTS,
        ),
        Tool(
            "pause_accounts",
            "暂停或恢复账号",
            "暂停账号（不再执行发布）或恢复。",
            Risk.WRITE,
            Role.OPERATOR,
            PauseAccounts,
            _pause_accounts,
            feature=Feature.ACCOUNTS,
        ),
        Tool(
            "tag_accounts",
            "账号标签",
            "给账号加上或去掉标签。",
            Risk.WRITE,
            Role.ADMIN,
            TagAccounts,
            _tag_accounts,
            feature=Feature.ACCOUNTS,
        ),
        Tool(
            "publish",
            "发布",
            "把一份平台稿发布到一个或多个账号，立即或定时。默认半自动：填好发布页后由成员自己点发布。"
            "发布前确认平台稿没有错误、账号登录正常。"
            f"一个任务最多 {MAX_PUBLISH_TARGETS} 个账号。",
            Risk.PUBLISH,
            Role.OPERATOR,
            Publish,
            _publish,
            _publish_summary,
            feature=Feature.PUBLISHING,
        ),
        Tool(
            "retry_publish",
            "重试发布",
            "重试失败的发布。结果待核对的发布不能由 AI 重试。",
            Risk.PUBLISH,
            Role.OPERATOR,
            JobRef,
            _retry,
            lambda t, a: "重试 " + _job_label(t, a.job_id),
            feature=Feature.PUBLISHING,
        ),
        Tool(
            "cancel_publish",
            "取消发布",
            "取消还没开始的发布。",
            Risk.PUBLISH,
            Role.OPERATOR,
            JobRef,
            _cancel,
            lambda t, a: "取消 " + _job_label(t, a.job_id),
            feature=Feature.PUBLISHING,
        ),
        Tool(
            "reschedule_publish",
            "改发布时间",
            "修改还没开始的发布的时间。",
            Risk.PUBLISH,
            Role.OPERATOR,
            Reschedule,
            _reschedule,
            lambda t, a: f"把 {_job_label(t, a.job_id)} 改到 {a.start_at or '立即'}",
            feature=Feature.PUBLISHING,
        ),
    ]
}


def summarize(tool: Tool, t: ToolContext, args: Any) -> str:
    """What a call will do, in words. Falls back to the tool's title when the details cannot be read."""
    if tool.summarize is None:
        return tool.title
    try:
        with t.session.begin_nested():
            return tool.summarize(t, args)[:500]
    except AppError as exc:
        return f"{tool.title}（{exc.message}）"
