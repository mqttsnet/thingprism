import io
import json
import os
import platform
import re
import shutil
import uuid
import zipfile
from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from thingprism import __version__
from thingprism.core.config import Settings
from thingprism.core.db import Base, utcnow
from thingprism.core.logbuffer import recent
from thingprism.core.migrate import current_revision, head_revision
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import RunnerKind
from thingprism.modules.publishing import service as publishing
from thingprism.modules.workspace.service import WorkspaceContext

RECENT_DAYS = 30
PROBLEMS_SHOWN = 50

README = """ThingPrism 诊断包

用途：排查问题时发给维护者。可以用任何解压工具打开，所有文件都是文本。

包含
- summary.json      版本、运行环境、数据库和数据结构版本、影响行为的设置
- workspace.json    本工作区各类数据的条数（不含内容）
- accounts.json     执行节点和平台账号的状态（不含账号名称、代理地址和登录信息）
- publishing.json   近 30 天发布任务和尝试的结果统计，以及最近出错的原因
- logs.txt          服务最近的警告和错误（已去掉网址、邮箱、IP、令牌和密钥）

不包含
- Cookie、登录状态和浏览器资料
- API Key、代理密码、执行节点令牌、服务密钥
- 作品、平台稿、资料、对话的标题和正文，素材文件
- 账号名称、成员姓名和邮箱
"""

_SCRUB = [
    (re.compile(r"tpr_[A-Za-z0-9_\-]+"), "tpr_<已隐藏>"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]+"), r"\1 <已隐藏>"),
    (re.compile(r"[a-z][a-z0-9+.\-]*://[^\s\"'<>]+", re.IGNORECASE), "<网址>"),
    (
        re.compile(
            r"(?i)\b(api[_-]?key|secret|token|password|passwd|cookie|sk)"
            r"([\"']?\s*[:=]\s*[\"']?|-)[^\s\"',;&]+"
        ),
        r"\1\2<已隐藏>",
    ),
    (re.compile(r"[\w.+\-]+@[\w\-]+(\.[\w\-]+)+"), "<邮箱>"),
    (re.compile(r"\b\d{1,3}(\.\d{1,3}){3}\b"), "<IP>"),
    (re.compile(r"(?<![\w/])(/Users|/home)/[^/\s]+"), r"\1/<用户>"),
]


def scrub(text: str) -> str:
    """Remove what may identify a person or let someone in: URLs, emails, IPs, tokens, keys."""
    for pattern, replacement in _SCRUB:
        text = pattern.sub(replacement, text)
    return text


def export(
    session: Session, ctx: WorkspaceContext, *, settings: Settings, engine: Engine
) -> tuple[str, bytes]:
    """The diagnostics package of this workspace: a file name and the zip's bytes."""
    now = utcnow()
    files = {
        "README.txt": README,
        "summary.json": _json(_summary(settings, engine, now)),
        "workspace.json": _json(_counts(session, ctx.workspace_id)),
        "accounts.json": _json(_accounts(session, ctx, settings)),
        "publishing.json": _json(_publishing(session, ctx, now)),
        "logs.txt": "\n".join(scrub(line) for line in recent.lines()) + "\n",
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return f"thingprism-diagnostics-{now:%Y%m%d-%H%M}.zip", buffer.getvalue()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n"


def _summary(settings: Settings, engine: Engine, now: datetime) -> dict[str, Any]:
    url = engine.url.render_as_string(hide_password=False)
    disk: dict[str, float] | None = None
    try:
        usage = shutil.disk_usage(settings.data_dir)
        disk = {"total_gb": round(usage.total / 2**30, 1), "free_gb": round(usage.free / 2**30, 1)}
    except OSError:
        pass
    return {
        "generated_at": now.isoformat(),
        "version": __version__,
        "commit": settings.commit,
        "python": platform.python_version(),
        "os": platform.platform(terse=True),
        "machine": platform.machine(),
        "cpus": os.cpu_count(),
        "database": engine.dialect.name,
        "schema_revision": current_revision(engine),
        "schema_head": head_revision(url),
        "data_disk": disk,
        "settings": {
            "embedded_runner": settings.embedded_runner,
            "runner_max_browsers": settings.runner_max_browsers,
            "auto_migrate": settings.auto_migrate,
            "cookie_secure": settings.cookie_secure,
            "session_days": settings.session_days,
            "max_upload_mb": settings.max_upload_mb,
            "secret_key_from": "environment"
            if settings.secret_key
            else "file"
            if settings.secret_key_file
            else "data volume",
            "stand_in_platforms": bool(settings.platform_origins),
        },
    }


def _counts(session: Session, workspace_id: uuid.UUID) -> dict[str, int]:
    """Rows per table that belongs to a workspace. New modules are counted without changes here."""
    counts: dict[str, int] = {}
    for table in Base.metadata.sorted_tables:
        if "workspace_id" in table.c:
            counts[table.name] = (
                session.scalar(
                    select(func.count()).select_from(table).where(table.c.workspace_id == workspace_id)
                )
                or 0
            )
    return dict(sorted(counts.items()))


def _accounts(session: Session, ctx: WorkspaceContext, settings: Settings) -> dict[str, Any]:
    runners = accounts.list_runners(session, ctx, embedded=settings.embedded_runner)
    remote = 0
    runner_rows = []
    for runner in runners:
        embedded = runner.kind == RunnerKind.EMBEDDED
        remote += 0 if embedded else 1
        runner_rows.append(
            {
                "label": "本机" if embedded else f"节点 {remote}",
                "kind": runner.kind,
                "online": runner.online,
                "last_seen_at": runner.last_seen_at,
                "version": runner.version,
                "browser": runner.browser,
                "platforms": runner.platforms,
                "environments": runner.environments,
            }
        )
    states: Counter[tuple[str, str, bool, bool, bool]] = Counter()
    for account in accounts.list_accounts(session, ctx):
        env = account.environment
        states[
            (account.platform, account.status.value, account.paused, env.runner_online, env.exit_changed)
        ] += 1
    return {
        "runners": runner_rows,
        "accounts": [
            {
                "platform": platform_id,
                "status": status,
                "paused": paused,
                "runner_online": online,
                "proxy_exit_changed": exit_changed,
                "count": count,
            }
            for (platform_id, status, paused, online, exit_changed), count in sorted(states.items())
        ],
    }


def _publishing(session: Session, ctx: WorkspaceContext, now: datetime) -> dict[str, Any]:
    jobs, attempts = publishing.facts(session, ctx, since=now - timedelta(days=RECENT_DAYS), until=now)
    summary = publishing.summary(session, ctx)
    problems = [a for a in attempts if a.outcome != "succeeded"][:PROBLEMS_SHOWN]
    return {
        "period_days": RECENT_DAYS,
        "attention_now": summary.attention,
        "jobs_by_status": dict(Counter(j.status.value for j in jobs)),
        "jobs_by_platform": dict(Counter(j.platform for j in jobs)),
        "confirmed_by": dict(Counter(j.completed_by for j in jobs if j.completed_by)),
        "attempts_by_outcome": dict(Counter(a.outcome for a in attempts)),
        "recent_problems": [
            {
                "ended_at": a.ended_at,
                "platform": a.platform,
                "outcome": a.outcome,
                "message": scrub(a.message),
            }
            for a in problems
        ],
    }
