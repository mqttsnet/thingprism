"""``insights.*``: how publishing went, and what the posts did on the platforms."""

import statistics
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import datetime, time, timedelta
from typing import Any

from pydantic import Field

from thingprism.core.db import utcnow
from thingprism.modules.insights import service as insights
from thingprism.modules.metrics import service as metrics
from thingprism.modules.metrics.schemas import METRIC_LABELS, SOURCE_LABELS, Metric, MetricPoint
from thingprism.modules.platforms import service as platforms
from thingprism.modules.publishing import service as publishing
from thingprism.modules.publishing.schemas import JobStatus

from .base import Args, Tool, ToolContext, when, zone


class InsightsArgs(Args):
    days: int = Field(default=7, ge=1, le=90, description="最近几天，含今天")
    platform: str = Field(default="")


def _insights(t: ToolContext, a: InsightsArgs) -> dict[str, Any]:
    offset = utcnow().astimezone(zone(t.timezone)).utcoffset() or timedelta()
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
    tz = zone(t.timezone)
    now = utcnow()
    first_day = now.astimezone(tz).date() - timedelta(days=a.days - 1)
    since = datetime.combine(first_day, time.min, tzinfo=tz)
    jobs, _ = publishing.facts(
        t.session, t.ctx, since=since, until=now, platform=a.platform or None, account_id=a.account_id
    )
    published = [
        j for j in jobs if j.status == JobStatus.SUCCEEDED and (a.work_id is None or j.work_id == a.work_id)
    ]
    points = metrics.latest(t.session, t.ws, [j.id for j in published])

    def local(job: Any) -> datetime:
        return (job.finished_at or job.created_at).astimezone(tz)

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
        seen = point.observed_at.astimezone(tz)
        return f"{point.value}（{SOURCE_LABELS[point.source]} · {seen:%m-%d %H:%M}）"

    sources: Counter[str] = Counter()
    for found in points.values():
        for point in found.values():
            sources[SOURCE_LABELS[point.source]] += 1
    return {
        "period": {"since": when(since), "until": when(now), "timezone": t.timezone},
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
                "published_at": when(local(j)),
                "time_slot": _slot(local(j).hour),
                "metrics": {p.metric.value: value(p) for p in points.get(j.id, {}).values()} or "未接入",
                "link": t.link(f"publish?job={j.id}"),
            }
            for j in published[:POSTS_SHOWN]
        ],
        "posts_shown": min(len(published), POSTS_SHOWN),
        "link": t.link("insights"),
    }


CAPABILITIES = [
    Tool(
        "publish_insights",
        "发布复盘",
        "最近几天的发布结果统计：按平台、账号、作品，失败原因和建议。",
        "insights.read",
        InsightsArgs,
        _insights,
    ),
    Tool(
        "post_metrics",
        "平台数据",
        "最近几天发出的帖子在平台上的数据（阅读/播放、点赞、评论、分享、收藏）：每条帖子的最新值和来源"
        "（官方接口、导入、手填），以及按平台稿、平台、账号、发布时段分组的样本量、合计和中位数。没有数据的是「未接入」。",
        "insights.read",
        MetricsArgs,
        _post_metrics,
        limit=20_000,
    ),
]
