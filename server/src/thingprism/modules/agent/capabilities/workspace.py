"""``workspace.*``: what every workspace has, whatever features it was given."""

from typing import Any

from thingprism.core.db import utcnow
from thingprism.modules.accounts import service as accounts
from thingprism.modules.content import service as content
from thingprism.modules.platforms import service as platforms
from thingprism.modules.publishing import service as publishing
from thingprism.modules.workspace.schemas import ROLE_RANK, Role

from .base import NoArgs, Tool, ToolContext, when, zone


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
    now = utcnow().astimezone(zone(t.timezone))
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
            "next_scheduled_at": when(summary.next_scheduled_at),
        },
        "runners": [
            {"name": r.name, "online": r.online, "last_seen_at": when(r.last_seen_at)} for r in runners
        ],
        "links": {"workbench": t.link(""), "publish": t.link("publish"), "accounts": t.link("accounts")},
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


CAPABILITIES = [
    Tool(
        "workspace_overview",
        "工作区概况",
        "工作区现在的概况：作品数、需要处理的平台稿、账号状态、发布统计、执行节点，以及当前时间。开始一件事前先看这个。",
        "workspace.read",
        NoArgs,
        _overview,
    ),
    Tool(
        "list_platforms",
        "平台规则",
        "支持的平台、内容形式和字数限制。",
        "workspace.read",
        NoArgs,
        _list_platforms,
    ),
]
